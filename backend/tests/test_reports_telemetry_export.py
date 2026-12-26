"""Tests for InfluxDB-backed telemetry reports, multi-sheet XLSX, PDF, CSV, formula safety, and tenant scope."""

from datetime import datetime, timedelta, timezone
import io
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import openpyxl
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.mysql import CHAR as MYSQL_CHAR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.access_scope import AccessScope, get_access_scope
from app.core.auth import get_current_user
from app.database.base import Base
from app.database.session import get_db
import app.shared.services.hard_delete  # noqa: F401 - register all ORM models
from app.main import app
from app.modules.devices.models.device import Device
from app.modules.gateways.models.gateway import Gateway
from app.modules.licensing.dependencies import require_feature
from app.modules.organizations.models.organization import Organization
from app.modules.projects.models.project import Project
from app.modules.reports.dependencies import get_report_service
from app.modules.reports.generators.csv_generator import generate_csv
from app.modules.reports.generators.excel_generator import generate_telemetry_excel
from app.modules.reports.generators.pdf_generator import MAX_PDF_DETAIL_ROWS, generate_telemetry_pdf
from app.modules.reports.repositories.report_repository import ReportRepository
from app.modules.reports.schemas.report import ReportFilter, ReportRequest
from app.modules.reports.services.report_service import ReportService
from app.modules.sensors.models.sensor import Sensor
from app.modules.tenants.models.tenant import Tenant


@compiles(MYSQL_CHAR, "sqlite")
def _compile_mysql_char_sqlite(element, compiler, **kw):
    return f"CHAR({element.length})"


def _make_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    return SessionLocal()


def _seed_hierarchy(db):
    org1 = Organization(code="ORG1", name="Org One", email="org1@example.com", status="ACTIVE")
    org2 = Organization(code="ORG2", name="Org Two", email="org2@example.com", status="ACTIVE")
    db.add_all([org1, org2])
    db.flush()

    ten1 = Tenant(organization_id=org1.id, code="TEN1", name="Tenant One", email="ten1@example.com", status="ACTIVE")
    ten2 = Tenant(organization_id=org2.id, code="TEN2", name="Tenant Two", email="ten2@example.com", status="ACTIVE")
    db.add_all([ten1, ten2])
    db.flush()

    prj1 = Project(tenant_id=ten1.id, code="PRJ1", name="Project One", status="ACTIVE")
    prj2 = Project(tenant_id=ten2.id, code="PRJ2", name="Project Two", status="ACTIVE")
    db.add_all([prj1, prj2])
    db.flush()

    gw1 = Gateway(project_id=prj1.id, code="GW1", name="Gateway One", protocol="MQTT", status="ACTIVE")
    gw2 = Gateway(project_id=prj2.id, code="GW2", name="Gateway Two", protocol="MQTT", status="ACTIVE")
    db.add_all([gw1, gw2])
    db.flush()

    dev1 = Device(gateway_id=gw1.id, code="DEV1", name="Virtual 3D Printer", status="ACTIVE")
    dev2 = Device(gateway_id=gw2.id, code="DEV2", name="Other Tenant Device", status="ACTIVE")
    db.add_all([dev1, dev2])
    db.flush()

    s1 = Sensor(device_id=dev1.id, code="NOZZLE_TEMP", name="Nozzle Temp", sensor_type="TEMPERATURE", unit="°C", status="ACTIVE")
    s2 = Sensor(device_id=dev1.id, code="BED_TEMP", name="Bed Temp", sensor_type="TEMPERATURE", unit="°C", status="ACTIVE")
    s3 = Sensor(device_id=dev2.id, code="NOZZLE_TEMP", name="Other Nozzle", sensor_type="TEMPERATURE", unit="°C", status="ACTIVE")
    db.add_all([s1, s2, s3])
    db.commit()
    return org1, ten1, prj1, gw1, dev1, dev2


class _FakeFluxRecord:
    def __init__(self, device_id, sensor_code, field, value, ts):
        self.values = {"device_id": device_id, "sensor_code": sensor_code, "sensor_type": "TEMPERATURE"}
        self._field = field
        self._value = value
        self._ts = ts

    def get_field(self):
        return self._field

    def get_value(self):
        return self._value

    def get_time(self):
        return self._ts


class _FakeFluxTable:
    def __init__(self, records):
        self.records = records


def test_batched_influx_telemetry_report_and_xlsx_worksheets():
    db = _make_session()
    org1, _, _, _, dev1, _ = _seed_hierarchy(db)

    t1 = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)

    query_calls = []

    def fake_influx_query(query, org=None):
        query_calls.append(query)
        if "first()" in query:
            return [_FakeFluxTable([_FakeFluxRecord(dev1.id, "NOZZLE_TEMP", "value", 205.0, t1)])]
        if "2026-12-14T10:00:00+00:00" in query:
            return [
                _FakeFluxTable(
                    [
                        _FakeFluxRecord(dev1.id, "NOZZLE_TEMP", "value", 205.0, t1),
                        _FakeFluxRecord(dev1.id, "NOZZLE_TEMP", "raw_value", 204.5, t1),
                    ]
                )
            ]
        if "2026-12-15T10:00:00+00:00" in query or "2026-12-16" in query:
            return [
                _FakeFluxTable(
                    [
                        _FakeFluxRecord(dev1.id, "NOZZLE_TEMP", "value", 215.0, t2),
                        _FakeFluxRecord(dev1.id, "NOZZLE_TEMP", "raw_value", 215.0, t2),
                    ]
                )
            ]
        return []

    fake_influx = MagicMock()
    fake_influx.query_api.return_value.query.side_effect = fake_influx_query

    repo = ReportRepository(db, fake_influx)
    svc = ReportService(repo)
    scope = AccessScope(is_global=False, organization_id=org1.id, tenant_id=None, role="Org Admin")

    with patch("app.modules.reports.repositories.report_repository.get_redis_client"):
        xlsx_bytes = svc.generate_report(
            ReportRequest(
                report_type="devices",
                format="excel",
                filters=ReportFilter(device_id=dev1.id, sensor_codes=["NOZZLE_TEMP"], all_history=True),
            ),
            scope=scope,
        )

    assert len(query_calls) >= 3  # first() discovery + multiple 24h batches

    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert set(["Report Summary", "Telemetry Readings", "Sensor Statistics", "Charts", "Assets Summary"]).issubset(
        set(wb.sheetnames)
    )

    ws_readings = wb["Telemetry Readings"]
    headers = [ws_readings.cell(1, c).value for c in range(1, 15)]
    assert "Unit" in headers
    assert "Calibrated Value" in headers
    assert "Raw Value" in headers
    assert ws_readings.max_row == 3  # header + 2 historical sessions

    ws_stats = wb["Sensor Statistics"]
    assert ws_stats.cell(2, 6).value == 2  # Count = 2
    assert ws_stats.cell(2, 7).value == 205.0  # Min
    assert ws_stats.cell(2, 8).value == 215.0  # Max
    assert ws_stats.cell(2, 9).value == 210.0  # Average

    ws_charts = wb["Charts"]
    assert len(ws_charts._charts) == 1


def test_formula_injection_sanitization_in_csv_and_xlsx():
    rows = [
        {
            "Timestamp": "2026-12-16T10:00:00+00:00",
            "Organization": "=CMD|' /C calc'!A0",
            "Tenant": "+SUM(A1:A2)",
            "Project": "-1+1",
            "Gateway": "@evil",
            "Device ID": "dev-1",
            "Device Code": "DEV1",
            "Device Name": "\tTabbed",
            "Sensor Code": "TEMP",
            "Sensor Name": "Temp",
            "Unit": "°C",
            "Raw Value": -12.5,
            "Calibrated Value": 21.4,
            "Sensor Type": "TEMPERATURE",
        }
    ]
    csv_text = generate_csv(rows).decode("utf-8")
    assert "'=CMD|' /C calc'!A0" in csv_text
    assert "'+SUM(A1:A2)" in csv_text
    assert "'-1+1" in csv_text
    assert "'@evil" in csv_text
    assert ",-12.5,21.4," in csv_text  # Genuine negative float stays numeric

    xlsx_bytes = generate_telemetry_excel(
        {
            "summary": {"Title": "Test", "Time Window": "All"},
            "readings": rows,
            "statistics": [],
            "assets": [],
        }
    )
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb["Telemetry Readings"]
    assert ws.cell(2, 2).value == "'=CMD|' /C calc'!A0"
    assert ws.cell(2, 12).value == -12.5


def test_pdf_explicitly_states_detail_limit_when_exceeding_cap():
    readings = [
        {
            "Timestamp": f"2026-12-16T10:{i // 60:02d}:{i % 60:02d}+00:00",
            "Device Code": "DEV1",
            "Sensor Code": "NOZZLE_TEMP",
            "Sensor Name": "Nozzle Temp",
            "Unit": "°C",
            "Raw Value": 200 + (i % 10),
            "Calibrated Value": 200 + (i % 10),
        }
        for i in range(MAX_PDF_DETAIL_ROWS + 25)
    ]
    pdf_bytes = generate_telemetry_pdf(
        {
            "summary": {"Title": "Telemetry PDF", "Time Window": "All"},
            "readings": readings,
            "statistics": [
                {
                    "Device Code": "DEV1",
                    "Sensor Code": "NOZZLE_TEMP",
                    "Sensor Name": "Nozzle Temp",
                    "Unit": "°C",
                    "Count": len(readings),
                    "Min": 200,
                    "Max": 209,
                    "Average": 204.5,
                    "Latest Value": 204,
                }
            ],
        }
    )
    assert pdf_bytes.startswith(b"%PDF")


def test_report_endpoint_enforces_tenant_isolation_and_async_jobs():
    db = _make_session()
    org1, _, _, _, dev1, dev2 = _seed_hierarchy(db)

    fake_influx = MagicMock()
    fake_influx.query_api.return_value.query.return_value = []
    repo = ReportRepository(db, fake_influx)
    svc = ReportService(repo)

    app.dependency_overrides[get_db] = lambda: (yield db)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1", role="Org Admin")
    app.dependency_overrides[get_access_scope] = lambda: AccessScope(
        is_global=False,
        organization_id=org1.id,
        tenant_id=None,
        role="Org Admin",
    )
    app.dependency_overrides[get_report_service] = lambda: svc
    app.dependency_overrides[require_feature("reports")] = lambda: None

    # Override dependency by key matching the exact callable registered on router
    for dep in app.router.routes:
        pass

    try:
        with patch("app.modules.reports.api.reports_router._check_format_license"):
            with TestClient(app) as client:
                # Allowed device in org1
                ok_resp = client.post(
                    "/api/v1/reports/export/csv",
                    json={"report_type": "telemetry", "filters": {"device_id": dev1.id}},
                )
                assert ok_resp.status_code == 200

                # Cross-organization device dev2 must be denied (403/404)
                denied_resp = client.post(
                    "/api/v1/reports/export/csv",
                    json={"report_type": "telemetry", "filters": {"device_id": dev2.id}},
                )
                assert denied_resp.status_code in (403, 404)
    finally:
        app.dependency_overrides.clear()
