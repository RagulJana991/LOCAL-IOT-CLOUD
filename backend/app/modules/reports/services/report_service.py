from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Optional
import uuid

from fastapi import HTTPException

from app.core.access_scope import AccessScope
from app.database.influx import get_influx_client
from app.database.redis import get_redis_client
from app.database.session import SessionLocal
from app.modules.reports.generators.csv_generator import generate_csv
from app.modules.reports.generators.excel_generator import generate_excel, generate_telemetry_excel
from app.modules.reports.generators.pdf_generator import generate_pdf, generate_telemetry_pdf
from app.modules.reports.repositories.report_repository import ReportRepository
from app.modules.reports.schemas.report import ReportExportJobResponse, ReportFilter, ReportRequest

logger = logging.getLogger(__name__)

TELEMETRY_ENABLED_REPORT_TYPES = {"telemetry", "devices", "device", "gateways", "gateway", "project"}
_EXPORT_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="report-export")
_JOB_TTL_SECONDS = 24 * 3600


def _jobs_dir() -> Path:
    path = Path(tempfile.gettempdir()) / "localiot-report-jobs"
    path.mkdir(parents=True, exist_ok=True)
    return path


class ReportService:
    def __init__(self, repository: ReportRepository):
        self.repository = repository

    @staticmethod
    def _should_include_telemetry(request: ReportRequest) -> bool:
        rtype = (request.report_type or "").lower()
        if rtype == "telemetry":
            return True
        if request.include_telemetry is not None:
            return request.include_telemetry
        if request.filters and request.filters.include_telemetry is not None:
            return request.filters.include_telemetry
        return rtype in TELEMETRY_ENABLED_REPORT_TYPES

    def get_report_data(
        self,
        report_type: str,
        filters: Optional[ReportFilter],
        scope: Optional[AccessScope] = None,
    ) -> List[Dict[str, Any]]:
        rtype = (report_type or "").lower()
        if rtype in {"devices", "device"}:
            return self.repository.get_devices(filters, scope)
        if rtype in {"gateways", "gateway"}:
            return self.repository.get_gateways(filters, scope)
        if rtype == "project":
            return self.repository.get_devices(filters, scope)
        if rtype == "alerts":
            return self.repository.get_alerts(filters, scope)
        if rtype == "rules":
            return self.repository.get_rules(filters, scope)
        if rtype == "telemetry":
            return self.repository.get_telemetry(filters, scope)
        if rtype == "dashboard":
            return self.repository.get_dashboard_snapshot(filters, scope)
        raise HTTPException(status_code=400, detail=f"Invalid report_type: {report_type}")

    def generate_report(
        self,
        request: ReportRequest,
        scope: Optional[AccessScope] = None,
    ) -> bytes:
        rtype = (request.report_type or "").lower()
        fmt = (request.format or "pdf").lower()
        include_telemetry = self._should_include_telemetry(request)

        if include_telemetry and rtype in TELEMETRY_ENABLED_REPORT_TYPES:
            assets: List[Dict[str, Any]] = []
            if rtype in {"devices", "device", "project"}:
                assets = self.repository.get_devices(request.filters, scope)
            elif rtype in {"gateways", "gateway"}:
                assets = self.repository.get_gateways(request.filters, scope)

            bundle = self.repository.get_telemetry_bundle(
                request.filters,
                scope,
                report_type=rtype,
                assets=assets,
            )
            if fmt == "excel":
                return generate_telemetry_excel(bundle)
            if fmt == "pdf":
                return generate_telemetry_pdf(bundle)
            if fmt == "csv":
                rows = bundle["readings"] or bundle["assets"]
                return generate_csv(rows)
            raise HTTPException(status_code=400, detail=f"Invalid format: {request.format}")

        data = self.get_report_data(rtype, request.filters, scope=scope)
        title = f"{rtype.capitalize()} Report"
        if fmt == "pdf":
            return generate_pdf(data, title)
        if fmt == "excel":
            return generate_excel(data, title)
        if fmt == "csv":
            return generate_csv(data)
        raise HTTPException(status_code=400, detail=f"Invalid format: {request.format}")

    # ------------------------------------------------------------------
    # Asynchronous Export Jobs (for large multi-day/full-history exports)
    # ------------------------------------------------------------------

    @staticmethod
    def _save_job_meta(job_id: str, meta: Dict[str, Any]) -> None:
        r = get_redis_client()
        r.setex(f"localiot:report:job:{job_id}", _JOB_TTL_SECONDS, json.dumps(meta))

    @staticmethod
    def _load_job_meta(job_id: str) -> Optional[Dict[str, Any]]:
        r = get_redis_client()
        raw = r.get(f"localiot:report:job:{job_id}")
        if not raw:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(raw)

    @staticmethod
    def _assert_job_access(meta: Dict[str, Any], scope: AccessScope) -> None:
        if scope.is_global:
            return
        if meta.get("organization_id") != scope.organization_id:
            raise HTTPException(status_code=403, detail="Not authorized to access this export job.")
        if scope.tenant_id and meta.get("tenant_id") != scope.tenant_id:
            raise HTTPException(status_code=403, detail="Not authorized to access this export job.")

    def start_export_job(
        self,
        request: ReportRequest,
        scope: AccessScope,
    ) -> ReportExportJobResponse:
        # Validate filter scope eagerly before launching async job
        self.repository._validate_filter_scope(request.filters, scope)

        job_id = str(uuid.uuid4())
        fmt = (request.format or "excel").lower()
        ext = "xlsx" if fmt == "excel" else fmt
        created_at = datetime.now(timezone.utc)
        meta: Dict[str, Any] = {
            "job_id": job_id,
            "status": "PENDING",
            "report_type": request.report_type,
            "format": fmt,
            "ext": ext,
            "total_readings": None,
            "truncated": False,
            "created_at": created_at.isoformat(),
            "completed_at": None,
            "error": None,
            "file_path": str(_jobs_dir() / f"{job_id}.{ext}"),
            "organization_id": scope.organization_id,
            "tenant_id": scope.tenant_id,
            "download_url": f"/api/v1/reports/jobs/{job_id}/download",
        }
        self._save_job_meta(job_id, meta)

        req_data = request.model_dump()
        scope_data = {
            "is_global": scope.is_global,
            "organization_id": scope.organization_id,
            "tenant_id": scope.tenant_id,
            "role": scope.role,
        }

        def _run_job() -> None:
            meta_local = dict(meta)
            meta_local["status"] = "RUNNING"
            self._save_job_meta(job_id, meta_local)
            db = SessionLocal()
            try:
                repo = ReportRepository(db, get_influx_client())
                svc = ReportService(repo)
                job_scope = AccessScope(**scope_data)
                job_req = ReportRequest(**req_data)
                content = svc.generate_report(job_req, scope=job_scope)
                Path(meta_local["file_path"]).write_bytes(content)

                meta_local["status"] = "COMPLETED"
                meta_local["completed_at"] = datetime.now(timezone.utc).isoformat()
                self._save_job_meta(job_id, meta_local)
            except Exception as exc:
                logger.exception(f"Async report export job {job_id} failed: {exc}")
                meta_local["status"] = "FAILED"
                meta_local["error"] = str(exc)
                meta_local["completed_at"] = datetime.now(timezone.utc).isoformat()
                self._save_job_meta(job_id, meta_local)
            finally:
                db.close()

        _EXPORT_EXECUTOR.submit(_run_job)
        return ReportExportJobResponse(**meta)

    def get_export_job(self, job_id: str, scope: AccessScope) -> ReportExportJobResponse:
        meta = self._load_job_meta(job_id)
        if not meta:
            raise HTTPException(status_code=404, detail="Export job not found.")
        self._assert_job_access(meta, scope)
        return ReportExportJobResponse(**meta)

    def get_export_job_file(self, job_id: str, scope: AccessScope) -> tuple[bytes, str, str]:
        meta = self._load_job_meta(job_id)
        if not meta:
            raise HTTPException(status_code=404, detail="Export job not found.")
        self._assert_job_access(meta, scope)
        if meta["status"] != "COMPLETED":
            raise HTTPException(status_code=409, detail=f"Export job is {meta['status']}.")
        file_path = Path(meta["file_path"])
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="Export file no longer exists.")
        return file_path.read_bytes(), meta["report_type"], meta["format"]
