"""
Phase 5A.3.2-F — Template Version Upgrades, Configuration Snapshots,
and Controlled Rollback automated test suite.

Uses isolated in-memory SQLite databases and synthetic fixtures matching the
Industrial 3D Printer upgrade scenario (v1.0.0 4 sensors -> v1.1.0 6 sensors):
  - Printer 02 (port 503): upgraded and rolled back
  - Printer 03 (port 504): reference device left untouched on v1.0.0

Does NOT touch live databases, PC2, or Mosquitto.
"""

from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.dialects.mysql import CHAR as MYSQL_CHAR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.access_scope import AccessScope, get_access_scope
from app.core.auth import get_current_user
from app.core.permissions import Role
from app.database.base import Base
import app.database.models  # noqa: F401
from app.database.session import get_db
from app.main import app
from app.modules.administration.models.audit_log import AuditLog
from app.modules.device_templates.constants import (
    AUDIT_TEMPLATE_ROLLBACK_APPLIED,
    AUDIT_TEMPLATE_SENSOR_DEACTIVATED,
    AUDIT_TEMPLATE_SENSOR_REACTIVATED,
    AUDIT_TEMPLATE_SNAPSHOT_CREATED,
    AUDIT_TEMPLATE_UPGRADE_APPLIED,
)
from app.modules.device_templates.models import (
    DeviceTemplate,
    DeviceTemplateAssignment,
    DeviceTemplateSensor,
    DeviceTemplateSnapshot,
    DeviceTemplateVersion,
)
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_capability import DeviceCapability
from app.modules.devices.models.device_credential import DeviceCredential
from app.modules.devices.models.device_protocol_config import DeviceProtocolConfig
from app.modules.gateways.models.gateway import Gateway
from app.modules.organizations.models.organization import Organization
from app.modules.projects.models.project import Project
from app.modules.sensors.models.sensor import Sensor
from app.modules.tenants.models.tenant import Tenant
from app.modules.users.models.user import User


@compiles(MYSQL_CHAR, "sqlite")
def _compile_mysql_char_sqlite(element, compiler, **kw):
    return f"CHAR({element.length})"


def _make_session_factory():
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
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)


def _use_actor(user, *, org_id=None, tenant_id=None, is_global=False):
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=user.id,
        first_name=user.first_name,
        last_name=user.last_name,
        email=user.email,
        role=user.role,
        is_active=True,
    )
    app.dependency_overrides[get_access_scope] = lambda: AccessScope(
        is_global=is_global,
        organization_id=org_id,
        tenant_id=tenant_id,
        role=user.role,
    )


def _modbus_rm(addr: int, *, data_type: str = "uint16", count: int = 1, unit_id: int = 1) -> str:
    return json.dumps(
        {
            "protocol": "MODBUS_TCP",
            "unit_id": unit_id,
            "function_code": 3,
            "register_address": addr,
            "register_offset": 0,
            "register_count": count,
            "data_type": data_type,
            "word_order": "big",
            "byte_order": "big",
            "scale": 1.0,
            "offset": 0.0,
        }
    )


def _add_template_sensor(
    db,
    version_id: str,
    code: str,
    name: str,
    sensor_type: str,
    unit: str,
    addr: int,
    *,
    reg_dt: str = "uint16",
    reg_count: int = 1,
    order: int = 0,
    scale: float = 1.0,
    sampling_interval: int = 5,
):
    ts = DeviceTemplateSensor(
        template_version_id=version_id,
        code=code,
        name=name,
        sensor_type=sensor_type,
        unit=unit,
        data_type="number",
        calibration_scale=scale,
        calibration_offset=0.0,
        sampling_interval=sampling_interval,
        register_mapping_json=_modbus_rm(addr, data_type=reg_dt, count=reg_count, unit_id=1),
        is_required=True,
        display_order=order,
        is_active=True,
    )
    db.add(ts)
    db.flush()
    return ts


def _seed(db):
    org_a = Organization(code="ORG_UPG_A", name="Org A", email="a@upg.local", status="ACTIVE")
    org_b = Organization(code="ORG_UPG_B", name="Org B", email="b@upg.local", status="ACTIVE")
    db.add_all([org_a, org_b])
    db.flush()

    ten_a = Tenant(organization_id=org_a.id, code="TEN_UPG_A", name="Tenant A", email="ta@upg.local", status="ACTIVE")
    ten_b = Tenant(organization_id=org_b.id, code="TEN_UPG_B", name="Tenant B", email="tb@upg.local", status="ACTIVE")
    db.add_all([ten_a, ten_b])
    db.flush()

    prj_a = Project(tenant_id=ten_a.id, code="PRJ_UPG_A", name="Project A", status="ACTIVE")
    prj_b = Project(tenant_id=ten_b.id, code="PRJ_UPG_B", name="Project B", status="ACTIVE")
    db.add_all([prj_a, prj_b])
    db.flush()

    gw_a = Gateway(project_id=prj_a.id, code="GW-UPG-A", name="Gateway A", protocol="MQTT", status="ACTIVE")
    gw_b = Gateway(project_id=prj_b.id, code="GW-UPG-B", name="Gateway B", protocol="MQTT", status="ACTIVE")
    db.add_all([gw_a, gw_b])
    db.flush()

    def _u(org_id, ten_id, email, role):
        u = User(
            organization_id=org_id,
            tenant_id=ten_id,
            first_name=role.split()[0],
            last_name="User",
            email=email,
            password_hash="hashed",
            role=role,
            status="ACTIVE",
            is_active=True,
        )
        db.add(u)
        db.flush()
        return u

    admin_a = _u(org_a.id, ten_a.id, "admin_a@upg.local", Role.ORG_ADMIN.value)
    op_a = _u(org_a.id, ten_a.id, "op_a@upg.local", Role.OPERATOR.value)
    viewer_a = _u(org_a.id, ten_a.id, "viewer_a@upg.local", Role.VIEWER.value)
    admin_b = _u(org_b.id, ten_b.id, "admin_b@upg.local", Role.ORG_ADMIN.value)

    tpl = DeviceTemplate(
        project_id=prj_a.id,
        code="TPL-3DP-SYNTH",
        name="Industrial 3D Printer Template",
        device_category="INDUSTRIAL",
        manufacturer="Synthetic",
        model="3DP-Pro",
        status="ACTIVE",
        created_by=admin_a.id,
    )
    db.add(tpl)
    db.flush()

    now = datetime.now(timezone.utc)
    v1 = DeviceTemplateVersion(
        template_id=tpl.id,
        version_number=1,
        version_label="1.0.0",
        connectivity_protocol="MODBUS_TCP",
        gateway_transport_protocol="MQTT",
        management_method="GATEWAY_MANAGED",
        protocol_config_json=json.dumps(
            {
                "port": 502,
                "function_code": 3,
                "polling_interval_sec": 5,
                "timeout_ms": 2000,
                "retries": 2,
            }
        ),
        capabilities_json=json.dumps(["HEARTBEAT", "TELEMETRY"]),
        status="PUBLISHED",
        published_at=now,
        published_by=admin_a.id,
    )
    v1_1 = DeviceTemplateVersion(
        template_id=tpl.id,
        version_number=2,
        version_label="1.1.0",
        connectivity_protocol="MODBUS_TCP",
        gateway_transport_protocol="MQTT",
        management_method="GATEWAY_MANAGED",
        protocol_config_json=json.dumps(
            {
                "port": 502,
                "function_code": 3,
                "polling_interval_sec": 5,
                "timeout_ms": 2000,
                "retries": 2,
                "keepalive_sec": 30,
            }
        ),
        capabilities_json=json.dumps(["HEARTBEAT", "TELEMETRY", "DIAGNOSTICS"]),
        status="PUBLISHED",
        published_at=now,
        published_by=admin_a.id,
        change_notes="Add Motor Current and Chamber Temperature sensors.",
    )
    v2_draft = DeviceTemplateVersion(
        template_id=tpl.id,
        version_number=3,
        version_label="2.0.0",
        connectivity_protocol="MODBUS_TCP",
        gateway_transport_protocol="MQTT",
        management_method="GATEWAY_MANAGED",
        status="DRAFT",
    )
    db.add_all([v1, v1_1, v2_draft])
    db.flush()

    # v1.0.0 — 4 sensors
    v1_s = [
        _add_template_sensor(db, v1.id, "NOZZLE_TEMP", "Nozzle Temperature", "TEMPERATURE", "C", 0, order=1, scale=0.1),
        _add_template_sensor(db, v1.id, "BED_TEMP", "Bed Temperature", "TEMPERATURE", "C", 1, order=2, scale=0.1),
        _add_template_sensor(db, v1.id, "POWER", "Power Consumption", "POWER", "W", 2, reg_dt="float32", reg_count=2, order=3),
        _add_template_sensor(db, v1.id, "PRINT_PROGRESS", "Print Progress", "STATUS", "%", 4, order=4, scale=0.1),
    ]

    # v1.1.0 — same 4 + MOTOR_CURRENT (reg 5) + CHAMBER_TEMP (reg 6)
    _add_template_sensor(db, v1_1.id, "NOZZLE_TEMP", "Nozzle Temperature", "TEMPERATURE", "C", 0, order=1, scale=0.1)
    _add_template_sensor(db, v1_1.id, "BED_TEMP", "Bed Temperature", "TEMPERATURE", "C", 1, order=2, scale=0.1)
    _add_template_sensor(db, v1_1.id, "POWER", "Power Consumption", "POWER", "W", 2, reg_dt="float32", reg_count=2, order=3)
    _add_template_sensor(db, v1_1.id, "PRINT_PROGRESS", "Print Progress", "STATUS", "%", 4, order=4, scale=0.1)
    _add_template_sensor(db, v1_1.id, "MOTOR_CURRENT", "Motor Current", "CURRENT", "A", 5, order=5, scale=0.01)
    _add_template_sensor(db, v1_1.id, "CHAMBER_TEMP", "Chamber Temperature", "TEMPERATURE", "C", 6, order=6, scale=0.1)

    def _provision_printer(code: str, name: str, port: int, unit_id: int = 1):
        dev = Device(
            gateway_id=gw_a.id,
            code=code,
            name=name,
            device_category="INDUSTRIAL",
            management_method="GATEWAY_MANAGED",
            connectivity_protocol="MODBUS_TCP",
            gateway_transport_protocol="MQTT",
            communication_mode="POLLING",
            ip_address="150.50.170.1",
            status="INACTIVE",
            enrollment_status="PENDING",
            is_active=True,
        )
        db.add(dev)
        db.flush()

        pc = DeviceProtocolConfig(
            device_id=dev.id,
            protocol="MODBUS_TCP",
            communication_mode="POLLING",
            config_json=json.dumps(
                {
                    "host": "150.50.170.1",
                    "port": port,
                    "unit_id": unit_id,
                    "function_code": 3,
                    "polling_interval_sec": 5,
                    "timeout_ms": 2000,
                    "retries": 2,
                    "uplink_protocol": "MQTT",
                }
            ),
            is_active=True,
        )
        db.add(pc)

        for key in ("HEARTBEAT", "TELEMETRY"):
            db.add(
                DeviceCapability(
                    device_id=dev.id,
                    capability_key=key,
                    display_name=key.title(),
                    category="template",
                    supported=True,
                    source="template",
                    is_active=True,
                )
            )

        for idx, ts in enumerate(v1_s):
            rm = json.loads(ts.register_mapping_json)
            rm["unit_id"] = unit_id
            db.add(
                Sensor(
                    device_id=dev.id,
                    code=ts.code,
                    name=ts.name,
                    sensor_type=ts.sensor_type,
                    unit=ts.unit,
                    data_type=ts.data_type,
                    calibration_scale=ts.calibration_scale,
                    calibration_offset=ts.calibration_offset,
                    sampling_interval=ts.sampling_interval,
                    register_mapping_json=json.dumps(rm),
                    status="ACTIVE",
                    last_reading_at=datetime(2026, 12, 28, 10, idx, 0, tzinfo=timezone.utc),
                    source="TEMPLATE",
                    template_version_id=v1.id,
                    template_sensor_id=ts.id,
                    is_active=True,
                )
            )

        asg = DeviceTemplateAssignment(
            device_id=dev.id,
            template_version_id=v1.id,
            assigned_by=admin_a.id,
            assigned_at=now,
            assignment_source="MANUAL",
            status="ACTIVE",
            application_status="APPLIED",
            applied_at=now,
            applied_by=admin_a.id,
            is_active=True,
        )
        db.add(asg)
        db.flush()
        return dev

    p2 = _provision_printer("VES-3DP-002", "Printer 02", port=503, unit_id=1)
    p3 = _provision_printer("VES-3DP-003", "Printer 03", port=504, unit_id=1)

    # Add an active credential on Printer 02 to confirm it is untouched & never leaked in snapshots
    cred = DeviceCredential(
        device_id=p2.id,
        key_id="cred-p2-001",
        name="Primary MQTT",
        secret_hash="super-secret-hash-do-not-expose",
        is_active=True,
    )
    db.add(cred)
    db.commit()

    return {
        "org_a": org_a,
        "org_b": org_b,
        "ten_a": ten_a,
        "ten_b": ten_b,
        "admin_a": admin_a,
        "op_a": op_a,
        "viewer_a": viewer_a,
        "admin_b": admin_b,
        "tpl": tpl,
        "v1": v1,
        "v1_1": v1_1,
        "v2_draft": v2_draft,
        "p2": p2,
        "p3": p3,
        "cred": cred,
    }


@pytest.fixture()
def env():
    sf = _make_session_factory()
    db = sf()
    data = _seed(db)

    def _override_get_db():
        s = sf()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_get_db
    _use_actor(data["admin_a"], org_id=data["org_a"].id, tenant_id=data["ten_a"].id)
    try:
        yield TestClient(app), sf, data
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_full_upgrade_idempotency_rollback_and_reupgrade(env):
    client, sf, d = env
    p2_id = d["p2"].id
    p3_id = d["p3"].id
    v1_1_id = d["v1_1"].id

    # 1. Check for updates on Printer 02 -> v1.1.0 detected as newer (+2 sensors)
    upd = client.get(f"/api/v1/devices/{p2_id}/template-updates")
    assert upd.status_code == 200, upd.text
    ub = upd.json()
    assert ub["has_applied_template"] is True
    assert ub["update_available"] is True
    assert ub["current_version_label"] == "1.0.0"
    assert ub["latest_version_label"] == "1.1.0"
    assert ub["rollback_available"] is False

    # 2. Preview upgrade (zero DB mutation)
    prev = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade/preview",
        json={"target_version_id": v1_1_id},
    )
    assert prev.status_code == 200, prev.text
    pb = prev.json()
    assert pb["mutated"] is False
    assert pb["applied_to_runtime"] is False
    assert pb["can_apply"] is True
    assert pb["metrics"]["current_active_sensors"] == 4
    assert pb["metrics"]["proposed_active_sensors"] == 6
    assert pb["metrics"]["sensors_added"] == 2
    assert pb["metrics"]["sensors_unchanged"] == 4
    assert pb["metrics"]["conflicts_count"] == 0
    assert {s["code"] for s in pb["sensors_added"]} == {"MOTOR_CURRENT", "CHAMBER_TEMP"}
    # Confirm port 503 and host preserved in preview
    preserved_map = {p["field"]: p["existing_value"] for p in pb["preserved_properties"]}
    assert preserved_map["port"] == 503
    assert preserved_map["ip_address / host"] == "150.50.170.1"
    assert preserved_map["unit_id"] == 1

    # Verify zero mutations occurred
    with sf() as s:
        assert len(list(s.scalars(select(Sensor).where(Sensor.device_id == p2_id)).all())) == 4
        assert len(list(s.scalars(select(DeviceTemplateSnapshot).where(DeviceTemplateSnapshot.device_id == p2_id)).all())) == 0

    # 3. Apply upgrade to Printer 02 (4 -> 6 active sensors)
    upg = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade",
        json={
            "target_version_id": v1_1_id,
            "expected_fingerprint": pb["configuration_fingerprint"],
            "reason": "Upgrade Printer 02 to v1.1.0",
        },
    )
    assert upg.status_code == 200, upg.text
    ub_res = upg.json()
    assert ub_res["idempotent_replay"] is False
    assert ub_res["assignment_source"] == "UPGRADE"
    assert ub_res["target_version_label"] == "1.1.0"
    assert ub_res["summary"]["sensors_created"] == 2
    assert ub_res["runtime_synchronized"] is False
    snap_id = ub_res["snapshot_id"]
    assert snap_id is not None

    # Record created UUIDs for reactivation check later
    with sf() as s:
        p2_sensors = {x.code: x for x in s.scalars(select(Sensor).where(Sensor.device_id == p2_id)).all()}
        assert len(p2_sensors) == 6
        assert sum(1 for x in p2_sensors.values() if x.is_active) == 6
        motor_uuid = p2_sensors["MOTOR_CURRENT"].id
        chamber_uuid = p2_sensors["CHAMBER_TEMP"].id
        nozzle_ts_before = p2_sensors["NOZZLE_TEMP"].last_reading_at
        assert nozzle_ts_before is not None

        # Verify unit_id from device preserved on newly created register mappings
        motor_rm = json.loads(p2_sensors["MOTOR_CURRENT"].register_mapping_json)
        assert motor_rm["register_address"] == 5
        assert motor_rm["unit_id"] == 1

        # Verify port 503 preserved on Printer 02
        p2_pc = json.loads(s.scalar(select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == p2_id)).config_json)
        assert p2_pc["port"] == 503
        assert p2_pc["host"] == "150.50.170.1"
        assert p2_pc["keepalive_sec"] == 30

        # Verify Printer 03 UNCHANGED on v1.0.0 with 4 sensors and port 504
        p3_sensors = list(s.scalars(select(Sensor).where(Sensor.device_id == p3_id)).all())
        assert len(p3_sensors) == 4
        p3_pc = json.loads(s.scalar(select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == p3_id)).config_json)
        assert p3_pc["port"] == 504
        p3_asg = s.scalar(
            select(DeviceTemplateAssignment).where(
                DeviceTemplateAssignment.device_id == p3_id,
                DeviceTemplateAssignment.status == "ACTIVE",
            )
        )
        assert p3_asg.template_version_id == d["v1"].id

        # Verify snapshot excludes secret material
        snap = s.get(DeviceTemplateSnapshot, snap_id)
        assert "super-secret-hash-do-not-expose" not in snap.snapshot_json
        assert "secret_hash" not in snap.snapshot_json
        assert json.loads(snap.snapshot_json)["auth_summary"]["active_key_count"] == 1

        # Verify credentials unchanged
        cred = s.get(DeviceCredential, d["cred"].id)
        assert cred.is_active is True
        assert cred.secret_hash == "super-secret-hash-do-not-expose"

        # Verify audit records created
        actions = set(s.scalars(select(AuditLog.action)).all())
        assert AUDIT_TEMPLATE_SNAPSHOT_CREATED in actions
        assert AUDIT_TEMPLATE_UPGRADE_APPLIED in actions

    # 4. Repeat upgrade request -> idempotent replay, no duplicates
    replay = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade",
        json={
            "target_version_id": v1_1_id,
            "expected_fingerprint": pb["configuration_fingerprint"],
        },
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["idempotent_replay"] is True
    with sf() as s:
        assert len(list(s.scalars(select(Sensor).where(Sensor.device_id == p2_id)).all())) == 6
        assert len(list(s.scalars(select(DeviceTemplateSnapshot).where(DeviceTemplateSnapshot.device_id == p2_id)).all())) == 1

    # 5. List snapshots
    snaps_resp = client.get(f"/api/v1/devices/{p2_id}/template-snapshots")
    assert snaps_resp.status_code == 200
    assert snaps_resp.json()["total"] == 1
    assert snaps_resp.json()["items"][0]["id"] == snap_id
    assert snaps_resp.json()["items"][0]["active_credential_count"] == 1

    # 6. Rollback preview (zero DB mutation)
    rb_prev = client.post(
        f"/api/v1/devices/{p2_id}/template-rollback/preview",
        json={"snapshot_id": snap_id},
    )
    assert rb_prev.status_code == 200, rb_prev.text
    rbp = rb_prev.json()
    assert rbp["mutated"] is False
    assert rbp["can_rollback"] is True
    assert rbp["current_active_sensors"] == 6
    assert rbp["restored_active_sensors"] == 4
    assert {x["code"] for x in rbp["sensors_to_deactivate"]} == {"MOTOR_CURRENT", "CHAMBER_TEMP"}

    # 7. Controlled rollback (6 -> 4 active sensors, NO deletion!)
    rb = client.post(
        f"/api/v1/devices/{p2_id}/template-rollback",
        json={
            "snapshot_id": snap_id,
            "expected_fingerprint": rbp["configuration_fingerprint"],
            "reason": "Restore v1.0.0 baseline",
        },
    )
    assert rb.status_code == 200, rb.text
    rbr = rb.json()
    assert rbr["assignment_source"] == "ROLLBACK"
    assert rbr["restored_version_label"] == "1.0.0"
    assert rbr["summary"]["sensors_deactivated"] == 2

    # Configuration endpoint reports 4 active inherited + 2 inactive preserved
    cfg = client.get(f"/api/v1/devices/{p2_id}/template-configuration").json()
    assert len(cfg["inherited_sensors"]) == 4
    assert len(cfg["inactive_sensors"]) == 2

    with sf() as s:
        p2_sensors = {x.code: x for x in s.scalars(select(Sensor).where(Sensor.device_id == p2_id)).all()}
        # Total rows preserved (NOT deleted)
        assert len(p2_sensors) == 6
        assert p2_sensors["MOTOR_CURRENT"].is_active is False
        assert p2_sensors["MOTOR_CURRENT"].status == "INACTIVE"
        assert p2_sensors["CHAMBER_TEMP"].is_active is False
        # Historical telemetry timestamp preserved
        assert p2_sensors["NOZZLE_TEMP"].last_reading_at == nozzle_ts_before
        # Credentials untouched
        assert s.get(DeviceCredential, d["cred"].id).is_active is True
        # Port preserved
        p2_pc = json.loads(s.scalar(select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == p2_id)).config_json)
        assert p2_pc["port"] == 503
        # Assignment history preserved (3 rows: MANUAL superseded, UPGRADE superseded, ROLLBACK active)
        asgs = list(s.scalars(select(DeviceTemplateAssignment).where(DeviceTemplateAssignment.device_id == p2_id)).all())
        assert len(asgs) == 3
        assert sum(1 for a in asgs if a.status == "ACTIVE") == 1
        assert AUDIT_TEMPLATE_ROLLBACK_APPLIED in set(s.scalars(select(AuditLog.action)).all())
        assert AUDIT_TEMPLATE_SENSOR_DEACTIVATED in set(s.scalars(select(AuditLog.action)).all())

    # 8. Re-upgrade v1.0.0 -> v1.1.0 reactivates original UUIDs (no duplicates!)
    prev2 = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade/preview",
        json={"target_version_id": v1_1_id},
    ).json()
    assert prev2["metrics"]["sensors_reactivated"] == 2
    upg2 = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade",
        json={
            "target_version_id": v1_1_id,
            "expected_fingerprint": prev2["configuration_fingerprint"],
        },
    )
    assert upg2.status_code == 200, upg2.text
    assert upg2.json()["summary"]["sensors_reactivated"] == 2
    assert upg2.json()["summary"]["sensors_created"] == 0
    with sf() as s:
        p2_sensors = {x.code: x for x in s.scalars(select(Sensor).where(Sensor.device_id == p2_id)).all()}
        assert len(p2_sensors) == 6
        assert p2_sensors["MOTOR_CURRENT"].id == motor_uuid
        assert p2_sensors["CHAMBER_TEMP"].id == chamber_uuid
        assert p2_sensors["MOTOR_CURRENT"].is_active is True
        assert AUDIT_TEMPLATE_SENSOR_REACTIVATED in set(s.scalars(select(AuditLog.action)).all())


def test_stale_preview_rejected_and_cross_tenant_and_rbac_enforced(env):
    client, sf, d = env
    p2_id = d["p2"].id
    v1_1_id = d["v1_1"].id

    # Stale preview fingerprint rejected (409)
    prev = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade/preview",
        json={"target_version_id": v1_1_id},
    ).json()
    with sf() as s:
        s.add(
            Sensor(
                device_id=p2_id,
                code="MANUAL_EXT",
                name="External Probe",
                sensor_type="TEMPERATURE",
                unit="C",
                data_type="number",
                status="ACTIVE",
                source="MANUAL",
                is_active=True,
            )
        )
        s.commit()

    stale = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade",
        json={
            "target_version_id": v1_1_id,
            "expected_fingerprint": prev["configuration_fingerprint"],
        },
    )
    assert stale.status_code == 409

    # Draft version rejected in preview/upgrade
    draft_prev = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade/preview",
        json={"target_version_id": d["v2_draft"].id},
    ).json()
    assert draft_prev["can_apply"] is False
    assert any("PUBLISHED" in msg for msg in draft_prev["blocking_issues"])

    # Manual sensor preserved as CUSTOM on valid upgrade
    fresh_prev = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade/preview",
        json={"target_version_id": v1_1_id},
    ).json()
    assert fresh_prev["can_apply"] is True
    assert any(s["code"] == "MANUAL_EXT" and s["classification"] == "CUSTOM" for s in fresh_prev["sensors_custom"])

    # Operator: read allowed, mutate forbidden (403)
    _use_actor(d["op_a"], org_id=d["org_a"].id, tenant_id=d["ten_a"].id)
    assert client.get(f"/api/v1/devices/{p2_id}/template-updates").status_code == 200
    assert client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade",
        json={"target_version_id": v1_1_id, "expected_fingerprint": fresh_prev["configuration_fingerprint"]},
    ).status_code == 403

    # Viewer: read forbidden (403)
    _use_actor(d["viewer_a"], org_id=d["org_a"].id, tenant_id=d["ten_a"].id)
    assert client.get(f"/api/v1/devices/{p2_id}/template-updates").status_code == 403

    # Cross-tenant admin B: 404 (no existence leak)
    _use_actor(d["admin_b"], org_id=d["org_b"].id, tenant_id=d["ten_b"].id)
    assert client.get(f"/api/v1/devices/{p2_id}/template-updates").status_code == 404
    assert client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade/preview",
        json={"target_version_id": v1_1_id},
    ).status_code == 404
    assert client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade",
        json={"target_version_id": v1_1_id, "expected_fingerprint": fresh_prev["configuration_fingerprint"]},
    ).status_code == 404
    assert client.get(f"/api/v1/devices/{p2_id}/template-snapshots").status_code == 404


def test_transaction_failure_rolls_back_atomically(env):
    client, sf, d = env
    p2_id = d["p2"].id
    v1_1_id = d["v1_1"].id

    prev = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade/preview",
        json={"target_version_id": v1_1_id},
    ).json()

    # Simulate failure right when recording the upgrade audit event
    with patch(
        "app.modules.device_templates.services.upgrade_engine.record_template_audit",
        side_effect=RuntimeError("Simulated DB failure"),
    ):
        with pytest.raises(RuntimeError, match="Simulated DB failure"):
            client.post(
                f"/api/v1/devices/{p2_id}/template-upgrade",
                json={
                    "target_version_id": v1_1_id,
                    "expected_fingerprint": prev["configuration_fingerprint"],
                },
            )

    # Confirm complete rollback: still 4 sensors, 0 snapshots, v1.0.0 still ACTIVE
    with sf() as s:
        assert len(list(s.scalars(select(Sensor).where(Sensor.device_id == p2_id)).all())) == 4
        assert len(list(s.scalars(select(DeviceTemplateSnapshot).where(DeviceTemplateSnapshot.device_id == p2_id)).all())) == 0
        active = s.scalar(
            select(DeviceTemplateAssignment).where(
                DeviceTemplateAssignment.device_id == p2_id,
                DeviceTemplateAssignment.status == "ACTIVE",
            )
        )
        assert active.template_version_id == d["v1"].id


def test_modified_removed_and_conflict_classifications(env):
    client, sf, d = env
    p2_id = d["p2"].id

    with sf() as s:
        # Add a manual sensor occupying register 5 -> conflicts with v1.1.0 MOTOR_CURRENT
        s.add(
            Sensor(
                device_id=p2_id,
                code="CUSTOM_REG5",
                name="Custom Reg5 Probe",
                sensor_type="CUSTOM",
                unit="V",
                data_type="number",
                register_mapping_json=_modbus_rm(5, data_type="uint16", count=1, unit_id=1),
                status="ACTIVE",
                source="MANUAL",
                is_active=True,
            )
        )
        # Create v1.2.0 that modifies NOZZLE_TEMP unit and removes PRINT_PROGRESS
        v1_2 = DeviceTemplateVersion(
            template_id=d["tpl"].id,
            version_number=4,
            version_label="1.2.0",
            connectivity_protocol="MODBUS_TCP",
            gateway_transport_protocol="MQTT",
            management_method="GATEWAY_MANAGED",
            status="PUBLISHED",
            published_at=datetime.now(timezone.utc),
            published_by=d["admin_a"].id,
        )
        s.add(v1_2)
        s.flush()
        _add_template_sensor(s, v1_2.id, "NOZZLE_TEMP", "Nozzle Temp K", "TEMPERATURE", "K", 0, order=1, scale=0.1)
        _add_template_sensor(s, v1_2.id, "BED_TEMP", "Bed Temperature", "TEMPERATURE", "C", 1, order=2, scale=0.1)
        _add_template_sensor(s, v1_2.id, "POWER", "Power Consumption", "POWER", "W", 2, reg_dt="float32", reg_count=2, order=3)
        v1_2_id = v1_2.id
        s.commit()

    # Register overlap with custom sensor blocks v1.1.0
    conflict_prev = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade/preview",
        json={"target_version_id": d["v1_1"].id},
    ).json()
    assert conflict_prev["can_apply"] is False
    assert any(c["code"] == "REGISTER_OVERLAP" for c in conflict_prev["conflicts"])

    # v1.2.0 reports MODIFIED, REMOVED, UNCHANGED, and CUSTOM
    mod_prev = client.post(
        f"/api/v1/devices/{p2_id}/template-upgrade/preview",
        json={"target_version_id": v1_2_id},
    ).json()
    assert mod_prev["can_apply"] is True
    assert {x["code"] for x in mod_prev["sensors_modified"]} == {"NOZZLE_TEMP"}
    assert {x["code"] for x in mod_prev["sensors_removed"]} == {"PRINT_PROGRESS"}
    assert {x["code"] for x in mod_prev["sensors_custom"]} == {"CUSTOM_REG5"}


def test_alembic_snapshot_migration_upgrade_and_downgrade():
    mig_path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "20261229_phase5a3_2f_template_snapshots.py"
    )
    spec = importlib.util.spec_from_file_location("mig_5a3_2f", mig_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    # Drop snapshot table to simulate pre-F state
    DeviceTemplateSnapshot.__table__.drop(bind=engine)
    assert not inspect(engine).has_table("device_template_snapshots")

    with engine.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mod.upgrade()
    assert inspect(engine).has_table("device_template_snapshots")

    with engine.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mod.downgrade()
    assert not inspect(engine).has_table("device_template_snapshots")
