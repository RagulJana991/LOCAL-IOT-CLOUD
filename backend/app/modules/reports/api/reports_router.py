from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import smtplib

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from app.core.access_scope import AccessScope, get_access_scope
from app.core.auth import get_current_user
from app.database.session import SessionLocal
from app.modules.licensing.dependencies import require_feature
from app.modules.licensing.services.feature_service import feature_service
from app.modules.reports.dependencies import get_report_service
from app.modules.reports.schemas.report import (
    ReportExportJobResponse,
    ReportFilter,
    ReportRequest,
)
from app.modules.reports.services.report_service import ReportService
from app.modules.settings.services.settings_service import SettingsService

router = APIRouter(
    prefix="/reports",
    tags=["Reports"],
    dependencies=[Depends(get_current_user), Depends(require_feature("reports"))],
)

MEDIA_TYPES = {
    "pdf": "application/pdf",
    "excel": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
}

EXTENSIONS = {
    "pdf": "pdf",
    "excel": "xlsx",
    "csv": "csv",
}


def _check_format_license(format: str) -> None:
    format_feature = f"reports_{format}"
    if not feature_service.is_feature_enabled(format_feature) and not feature_service.is_feature_enabled("reports_all"):
        if format_feature in feature_service.features and not feature_service.features[format_feature]:
            raise HTTPException(status_code=403, detail=f"Export format {format} is explicitly disabled by your license.")


@router.post("/export/{format}")
def export_report(
    format: str,
    request: ReportRequest,
    email_to: str | None = None,
    service: ReportService = Depends(get_report_service),
    scope: AccessScope = Depends(get_access_scope),
):
    _check_format_license(format)
    request.format = format
    file_bytes = service.generate_report(request, scope=scope)

    if email_to:
        try:
            with SessionLocal() as db:
                settings_svc = SettingsService(db)
                email_cfg = settings_svc.get_category_settings("email")

                if email_cfg and email_cfg.get("smtpHost"):
                    msg = MIMEMultipart()
                    msg["From"] = email_cfg.get("senderEmail", "noreply@localiot.com")
                    msg["To"] = email_to
                    msg["subject"] = f"LocalIoTCloud - {request.report_type.capitalize()} Report ({format.upper()})"

                    body = (
                        f"Hello,\n\nPlease find attached your generated {request.report_type.capitalize()} "
                        f"report ({format.upper()}).\n\nBest regards,\nLocalIoTCloud Platform"
                    )
                    msg.attach(MIMEText(body, "plain"))

                    filename = f"{request.report_type}_report.{EXTENSIONS.get(format, 'bin')}"
                    part = MIMEApplication(file_bytes, Name=filename)
                    part["Content-Disposition"] = f'attachment; filename="{filename}"'
                    msg.attach(part)

                    server = smtplib.SMTP(email_cfg.get("smtpHost"), int(email_cfg.get("smtpPort", 587)), timeout=15)
                    server.starttls()
                    if email_cfg.get("username") and email_cfg.get("password"):
                        server.login(email_cfg.get("username"), email_cfg.get("password"))
                    server.send_message(msg)
                    server.quit()
        except Exception as err:
            raise HTTPException(status_code=500, detail=f"Failed to email report: {str(err)}")

    headers = {
        "Content-Disposition": f"attachment; filename={request.report_type}_report.{EXTENSIONS.get(format, 'bin')}"
    }
    return Response(
        content=file_bytes,
        media_type=MEDIA_TYPES.get(format, "application/octet-stream"),
        headers=headers,
    )


@router.post("/jobs/{format}", response_model=ReportExportJobResponse)
def start_export_job(
    format: str,
    request: ReportRequest,
    service: ReportService = Depends(get_report_service),
    scope: AccessScope = Depends(get_access_scope),
):
    _check_format_license(format)
    request.format = format
    return service.start_export_job(request, scope)


@router.get("/jobs/{job_id}", response_model=ReportExportJobResponse)
def get_export_job(
    job_id: str,
    service: ReportService = Depends(get_report_service),
    scope: AccessScope = Depends(get_access_scope),
):
    return service.get_export_job(job_id, scope)


@router.get("/jobs/{job_id}/download")
def download_export_job(
    job_id: str,
    service: ReportService = Depends(get_report_service),
    scope: AccessScope = Depends(get_access_scope),
):
    content, report_type, fmt = service.get_export_job_file(job_id, scope)
    headers = {
        "Content-Disposition": f"attachment; filename={report_type}_report.{EXTENSIONS.get(fmt, 'bin')}"
    }
    return Response(
        content=content,
        media_type=MEDIA_TYPES.get(fmt, "application/octet-stream"),
        headers=headers,
    )


@router.get("/devices")
def get_devices_report(
    service: ReportService = Depends(get_report_service),
    scope: AccessScope = Depends(get_access_scope),
):
    return service.get_report_data("devices", ReportFilter(), scope=scope)


@router.get("/telemetry")
def get_telemetry_report(
    service: ReportService = Depends(get_report_service),
    scope: AccessScope = Depends(get_access_scope),
):
    return service.get_report_data("telemetry", ReportFilter(), scope=scope)


@router.get("/alerts")
def get_alerts_report(
    service: ReportService = Depends(get_report_service),
    scope: AccessScope = Depends(get_access_scope),
):
    return service.get_report_data("alerts", ReportFilter(), scope=scope)


@router.get("/rules")
def get_rules_report(
    service: ReportService = Depends(get_report_service),
    scope: AccessScope = Depends(get_access_scope),
):
    return service.get_report_data("rules", ReportFilter(), scope=scope)


@router.get("/gateways")
def get_gateways_report(
    service: ReportService = Depends(get_report_service),
    scope: AccessScope = Depends(get_access_scope),
):
    return service.get_report_data("gateways", ReportFilter(), scope=scope)


@router.get("/dashboard")
def get_dashboard_report(
    service: ReportService = Depends(get_report_service),
    scope: AccessScope = Depends(get_access_scope),
):
    return service.get_report_data("dashboard", ReportFilter(), scope=scope)
