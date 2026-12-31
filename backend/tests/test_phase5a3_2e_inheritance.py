"""
Phase 5A.3.2-E — Automatic Sensor and Protocol Configuration Inheritance tests.

Uses isolated in-memory SQLite databases and synthetic reference fixtures.
Does NOT touch live databases, TPL-3DP-001, VES-3DP-002, PC2, or Mosquitto.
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
from fastapi import HTTPException, status
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.dialects.mysql import CHAR as MYSQL_CHAR
from sqlalchemy.exc import IntegrityError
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
    AUDIT_DEVICE_CREATED_FROM_TEMPLATE,
    AUDIT_TEMPLATE_CAPABILITIES_APPLIED,
    AUDIT_TEMPLATE_CONFIGURATION_APPLIED,
    AUDIT_TEMPLATE_PROTOCOL_DEFAULTS_APPLIED,
    AUDIT_TEMPLATE_SENSORS_INSTANTIATED,
)
from app.modules.device_templates.models import (
    DeviceTemplate,
    DeviceTemplateAssignment,
    DeviceTemplateSensor,
    DeviceTemplateVersion,
)
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_capability import DeviceCapability
from app.modules.devices.models.device_credential import DeviceCredential
from app.modules.devices.models.device_protocol_config import DeviceProtocolConfig
from app.modules.devices.services.protocol_config_service import ProtocolConfigService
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


def _assert_utc(ts: str | None) -> None:
    assert ts is not None
    assert ts.endswith("Z") or ts.endswith("+00:00"), f"Expected UTC offset on '{ts}'"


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


def _seed(db):
    org_a = Organization(code="ORG_INH_A", name="Org A", email="a@inh.local", status="ACTIVE")
    org_b = Organization(code="ORG_INH_B", name="Org B", email="b@inh.local", status="ACTIVE")
    db.add_all([org_a, org_b])
    db.flush()

    ten_a = Tenant(organization_id=org_a.id, code="TEN_INH_A", name="Tenant A", email="ta@inh.local", status="ACTIVE")
    ten_b = Tenant(organization_id=org_b.id, code="TEN_INH_B", name="Tenant B", email="tb@inh.local", status="ACTIVE")
    db.add_all([ten_a, ten_b])
    db.flush()

    prj_a1 = Project(tenant_id=ten_a.id, code="PRJ_INH_1", name="Project 1", status="ACTIVE")
    prj_a2 = Project(tenant_id=ten_a.id, code="PRJ_INH_2", name="Project 2", status="ACTIVE")
    prj_b1 = Project(tenant_id=ten_b.id, code="PRJ_INH_B", name="Project B", status="ACTIVE")
    db.add_all([prj_a1, prj_a2, prj_b1])
    db.flush()

    gw_a1 = Gateway(project_id=prj_a1.id, code="GW-INH-1", name="Gateway 1", protocol="MQTT", status="ACTIVE")
    gw_a2 = Gateway(project_id=prj_a2.id, code="GW-INH-2", name="Gateway 2", protocol="MQTT", status="ACTIVE")
    gw_b1 = Gateway(project_id=prj_b1.id, code="GW-INH-B", name="Gateway B", protocol="MQTT", status="ACTIVE")
    db.add_all([gw_a1, gw_a2, gw_b1])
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

    admin_a = _u(org_a.id, ten_a.id, "admin_a@inh.local", Role.ORG_ADMIN.value)
    op_a = _u(org_a.id, ten_a.id, "op_a@inh.local", Role.OPERATOR.value)
    viewer_a = _u(org_a.id, ten_a.id, "viewer_a@inh.local", Role.VIEWER.value)
    admin_b = _u(org_b.id, ten_b.id, "admin_b@inh.local", Role.ORG_ADMIN.value)

    # Synthetic 3D printer template matching reference structure (4 sensors, FLOAT32 POWER)
    tpl = DeviceTemplate(
        project_id=prj_a1.id,
        code="SYNTH-3DP-001",
        name="Synthetic 3D Printer",
        device_category="INDUSTRIAL",
        manufacturer="Synthetic Additive",
        model="SimPrint-X1",
        status="ACTIVE",
        created_by=admin_a.id,
    )
    db.add(tpl)
    db.flush()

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
                "uplink_protocol": "MQTT",
            }
        ),
        capabilities_json=json.dumps(["TELEMETRY", "HEARTBEAT", "REMOTE_COMMANDS"]),
        status="PUBLISHED",
        published_at=datetime.now(timezone.utc),
        published_by=admin_a.id,
    )
    v2_draft = DeviceTemplateVersion(
        template_id=tpl.id,
        version_number=2,
        version_label="2.0.0",
        connectivity_protocol="MODBUS_TCP",
        gateway_transport_protocol="MQTT",
        management_method="GATEWAY_MANAGED",
        status="DRAFT",
    )
    v3_pub = DeviceTemplateVersion(
        template_id=tpl.id,
        version_number=3,
        version_label="3.0.0",
        connectivity_protocol="MODBUS_TCP",
        gateway_transport_protocol="MQTT",
        management_method="GATEWAY_MANAGED",
        status="PUBLISHED",
        published_at=datetime.now(timezone.utc),
        published_by=admin_a.id,
    )
    db.add_all([v1, v2_draft, v3_pub])
    db.flush()

    def _add_s(ver_id, code, name, stype, unit, addr, count, dt, scale, mn, mx, order):
        s = DeviceTemplateSensor(
            template_version_id=ver_id,
            code=code,
            name=name,
            sensor_type=stype,
            unit=unit,
            data_type="number",
            min_value=mn,
            max_value=mx,
            sampling_interval=5,
            calibration_scale=1.0,
            calibration_offset=0.0,
            register_mapping_json=json.dumps(
                {
                    "protocol": "MODBUS_TCP",
                    "unit_id": 1,  # template compatibility default — must NOT be silently assumed!
                    "function_code": 3,
                    "register_address": addr,
                    "register_offset": 0,
                    "register_count": count,
                    "data_type": dt,
                    "word_order": "big",
                    "byte_order": "big",
                    "scale": scale,
                    "offset": 0.0,
                }
            ),
            is_required=True,
            display_order=order,
        )
        db.add(s)
        return s

    s1 = _add_s(v1.id, "NOZZLE_TEMP", "Nozzle Temperature", "TEMPERATURE", "C", 0, 1, "uint16", 0.1, 0, 350, 1)
    s2 = _add_s(v1.id, "BED_TEMP", "Bed Temperature", "TEMPERATURE", "C", 1, 1, "uint16", 0.1, 0, 150, 2)
    s3 = _add_s(v1.id, "POWER", "Power Consumption", "POWER", "W", 2, 2, "float32", 1.0, 0, 5000, 3)
    s4 = _add_s(v1.id, "PRINT_PROGRESS", "Print Progress", "CUSTOM", "%", 4, 1, "uint16", 0.1, 0, 100, 4)

    # Archived template
    arch_tpl = DeviceTemplate(
        project_id=prj_a1.id,
        code="SYNTH-ARCH",
        name="Archived Template",
        device_category="INDUSTRIAL",
        status="ARCHIVED",
    )
    db.add(arch_tpl)
    db.flush()
    arch_v = DeviceTemplateVersion(
        template_id=arch_tpl.id,
        version_number=1,
        version_label="1.0.0",
        connectivity_protocol="MODBUS_TCP",
        status="PUBLISHED",
        published_at=datetime.now(timezone.utc),
    )
    db.add(arch_v)

    # Synthetic enrolled device (PENDING / INACTIVE) with existing custom sensor + credential + telemetry timestamp
    pending_dev = Device(
        gateway_id=gw_a1.id,
        code="SYNTH-DEV-002",
        external_device_id="SYNTH-DEV-002",
        name="Synthetic Pending Printer",
        device_category="INDUSTRIAL",
        management_method="GATEWAY_MANAGED",
        connectivity_protocol="MODBUS_TCP",
        gateway_transport_protocol="MQTT",
        communication_mode="POLLING",
        enrollment_status="PENDING",
        status="INACTIVE",
        is_active=True,
    )
    other_prj_dev = Device(
        gateway_id=gw_a2.id,
        code="SYNTH-OTHER-01",
        name="Other Project Printer",
        device_category="INDUSTRIAL",
        management_method="GATEWAY_MANAGED",
        connectivity_protocol="MODBUS_TCP",
        status="INACTIVE",
        is_active=True,
    )
    db.add_all([pending_dev, other_prj_dev])
    db.flush()

    last_ts = datetime(2026, 12, 20, 10, 0, 0)
    custom_sensor = Sensor(
        device_id=pending_dev.id,
        code="CHAMBER_CUST",
        name="Custom Chamber Sensor",
        sensor_type="TEMPERATURE",
        unit="C",
        data_type="number",
        status="ACTIVE",
        last_reading_at=last_ts,
        source="MANUAL",
        register_mapping_json=json.dumps(
            {
                "protocol": "MODBUS_TCP",
                "unit_id": 7,
                "function_code": 3,
                "register_address": 20,
                "register_offset": 0,
                "register_count": 1,
                "data_type": "uint16",
                "word_order": "big",
                "byte_order": "big",
                "scale": 0.1,
                "offset": 0.0,
            }
        ),
    )
    cred = DeviceCredential(
        device_id=pending_dev.id,
        key_id="kid_synth_preserve",
        secret_hash="z" * 64,
        name="Primary",
        is_active=True,
    )
    existing_cap = DeviceCapability(
        device_id=pending_dev.id,
        capability_key="CUSTOM_DIAG",
        display_name="Custom Diag",
        category="custom",
        supported=True,
        source="manual",
    )
    db.add_all([custom_sensor, cred, existing_cap])
    db.commit()

    return {
        "org_a": org_a,
        "org_b": org_b,
        "ten_a": ten_a,
        "ten_b": ten_b,
        "prj_a1": prj_a1,
        "prj_a2": prj_a2,
        "gw_a1": gw_a1,
        "gw_a2": gw_a2,
        "gw_b1": gw_b1,
        "admin_a": admin_a,
        "op_a": op_a,
        "viewer_a": viewer_a,
        "admin_b": admin_b,
        "tpl": tpl,
        "v1": v1,
        "v2_draft": v2_draft,
        "v3_pub": v3_pub,
        "arch_v": arch_v,
        "tpl_sensors": [s1, s2, s3, s4],
        "pending_dev": pending_dev,
        "other_prj_dev": other_prj_dev,
        "custom_sensor": custom_sensor,
        "last_ts": last_ts,
        "cred": cred,
    }


@pytest.fixture()
def env():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    data = _seed(db)
    app.dependency_overrides[get_db] = lambda: db
    _use_actor(data["admin_a"], org_id=data["org_a"].id)
    client = TestClient(app)
    try:
        yield {"db": db, "client": client, "data": data}
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_create_device_from_template_idempotent_no_credentials_no_activation(env):
    client, db, data = env["client"], env["db"], env["data"]

    # 1. Preview missing deployment host & unit_id -> blocked (NO silent unit_id=1!)
    miss = client.post(
        "/api/v1/devices/from-template/preview",
        json={
            "gateway_id": data["gw_a1"].id,
            "template_version_id": data["v1"].id,
            "code": "NEW-3DP-01",
            "name": "New 3D Printer 01",
            "deployment": {},
        },
    )
    assert miss.status_code == 200, miss.text
    mb = miss.json()
    assert mb["can_apply"] is False
    assert mb["mutated"] is False
    assert "host" in mb["missing_deployment_fields"]
    assert "unit_id" in mb["missing_deployment_fields"]

    # 2. Preview with explicit deployment host & unit_id=7
    prev = client.post(
        "/api/v1/devices/from-template/preview",
        json={
            "gateway_id": data["gw_a1"].id,
            "template_version_id": data["v1"].id,
            "code": "NEW-3DP-01",
            "name": "New 3D Printer 01",
            "deployment": {"host": "10.20.30.40", "unit_id": 7},
        },
    )
    assert prev.status_code == 200, prev.text
    pb = prev.json()
    assert pb["can_apply"] is True
    assert pb["mutated"] is False
    assert pb["applied_to_runtime"] is False
    assert len(pb["sensors_to_create"]) == 4
    fp = pb["configuration_fingerprint"]
    assert len(fp) == 64
    power_plan = next(s for s in pb["sensors_to_create"] if s["code"] == "POWER")
    assert power_plan["register_mapping"]["data_type"] == "float32"
    assert power_plan["register_mapping"]["register_count"] == 2
    assert power_plan["register_mapping"]["unit_id"] == 7

    # 3. Create with Idempotency-Key
    create_payload = {
        "gateway_id": data["gw_a1"].id,
        "template_version_id": data["v1"].id,
        "code": "NEW-3DP-01",
        "name": "New 3D Printer 01",
        "serial_number": "SN-TEST-001",
        "deployment": {"host": "10.20.30.40", "unit_id": 7},
        "expected_fingerprint": fp,
    }
    res = client.post(
        "/api/v1/devices/from-template",
        json=create_payload,
        headers={"Idempotency-Key": "idem-3dp-001"},
    )
    assert res.status_code == 201, res.text
    rb = res.json()
    assert rb["configuration_applied"] is True
    assert rb["runtime_synchronized"] is False
    assert rb["credentials_provisioned"] is False
    assert rb["device_status"] == "INACTIVE"
    assert rb["enrollment_status"] == "PENDING"
    assert rb["idempotent_replay"] is False
    assert rb["summary"]["sensors_created"] == 4
    assert rb["summary"]["capabilities_created"] == 3
    _assert_utc(rb["applied_at"])

    # Verify independent sensor UUIDs, provenance, and zero auto-credentials
    new_dev_id = rb["device_id"]
    tpl_sensor_ids = {s.id for s in data["tpl_sensors"]}
    created_sensors = db.scalars(select(Sensor).where(Sensor.device_id == new_dev_id)).all()
    assert len(created_sensors) == 4
    for cs in created_sensors:
        assert cs.id not in tpl_sensor_ids
        assert cs.source == "TEMPLATE"
        assert cs.template_version_id == data["v1"].id
        assert cs.template_sensor_id in tpl_sensor_ids
        assert cs.last_reading_at is None
        assert cs.register_mapping["unit_id"] == 7
    assert db.scalars(select(DeviceCredential).where(DeviceCredential.device_id == new_dev_id)).all() == []

    # Compatible with ProtocolConfigService.get_industrial_profile
    profile = ProtocolConfigService.get_industrial_profile(db, new_dev_id)
    assert profile["equipment_protocol"] == "MODBUS_TCP"
    assert profile["modbus_tcp"]["unit_id"] == 7
    assert profile["modbus_tcp"]["host"] == "10.20.30.40"
    assert len(profile["sensor_mappings"]) == 4

    # 4. Idempotent replay returns 200 without duplicating device or sensors
    replay = client.post(
        "/api/v1/devices/from-template",
        json=create_payload,
        headers={"Idempotency-Key": "idem-3dp-001"},
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["device_id"] == new_dev_id

    # Same Idempotency-Key with different device code -> 409
    bad_replay = client.post(
        "/api/v1/devices/from-template",
        json={**create_payload, "code": "OTHER-CODE"},
        headers={"Idempotency-Key": "idem-3dp-001"},
    )
    assert bad_replay.status_code == 409

    # Audit events recorded
    actions = set(db.scalars(select(AuditLog.action).where(AuditLog.module == "DeviceTemplates")).all())
    for expected in (
        AUDIT_DEVICE_CREATED_FROM_TEMPLATE,
        AUDIT_TEMPLATE_CONFIGURATION_APPLIED,
        AUDIT_TEMPLATE_SENSORS_INSTANTIATED,
        AUDIT_TEMPLATE_PROTOCOL_DEFAULTS_APPLIED,
        AUDIT_TEMPLATE_CAPABILITIES_APPLIED,
    ):
        assert expected in actions, f"Missing audit action: {expected}"


def test_apply_existing_device_converts_metadata_assignment_preserves_custom_and_creds(env):
    client, db, data = env["client"], env["db"], env["data"]
    dev_id = data["pending_dev"].id

    # 1. Create Phase C metadata-only assignment first
    meta = client.post(
        f"/api/v1/devices/{dev_id}/template-assignment",
        json={"template_version_id": data["v1"].id},
    )
    assert meta.status_code == 201
    assert meta.json()["application_status"] == "ASSIGNED_ONLY"
    assert meta.json()["configuration_applied"] is False

    # 2. Preview application -> preserves custom sensor & existing capability
    prev = client.post(
        f"/api/v1/devices/{dev_id}/template-preview",
        json={
            "template_version_id": data["v1"].id,
            "deployment": {"host": "10.20.30.50", "unit_id": 7},
        },
    )
    assert prev.status_code == 200, prev.text
    pb = prev.json()
    assert pb["can_apply"] is True
    assert pb["existing_application_status"] == "ASSIGNED_ONLY"
    assert len(pb["sensors_to_create"]) == 4
    assert [s["code"] for s in pb["existing_custom_sensors"]] == ["CHAMBER_CUST"]
    fp = pb["configuration_fingerprint"]

    # 3. Stale fingerprint rejected with 409
    stale = client.post(
        f"/api/v1/devices/{dev_id}/template-apply",
        json={
            "template_version_id": data["v1"].id,
            "deployment": {"host": "10.20.30.50", "unit_id": 7},
            "expected_fingerprint": "0" * 64,
        },
    )
    assert stale.status_code == 409

    # 4. Apply cleanly -> promotes metadata-only assignment to APPLIED
    applied = client.post(
        f"/api/v1/devices/{dev_id}/template-apply",
        json={
            "template_version_id": data["v1"].id,
            "deployment": {"host": "10.20.30.50", "unit_id": 7},
            "expected_fingerprint": fp,
        },
    )
    assert applied.status_code == 200, applied.text
    ab = applied.json()
    assert ab["assignment_id"] == meta.json()["id"]  # promoted in-place, no duplicate active row!
    assert ab["application_status"] == "APPLIED"
    assert ab["configuration_applied"] is True
    assert ab["runtime_synchronized"] is False
    assert ab["credentials_provisioned"] is True  # reflects existing credential accurately!
    assert ab["device_status"] == "INACTIVE"
    assert ab["enrollment_status"] == "PENDING"
    assert ab["summary"]["sensors_created"] == 4
    assert ab["summary"]["custom_sensors_preserved"] == 1
    assert ab["summary"]["capabilities_created"] == 3
    assert ab["summary"]["capabilities_preserved"] == 1

    # Verify custom sensor, historical last_reading_at, and existing credential untouched
    reloaded_cust = db.get(Sensor, data["custom_sensor"].id)
    assert reloaded_cust is not None
    assert reloaded_cust.last_reading_at == data["last_ts"]
    assert reloaded_cust.source == "MANUAL"
    creds = db.scalars(select(DeviceCredential).where(DeviceCredential.device_id == dev_id)).all()
    assert [c.key_id for c in creds] == ["kid_synth_preserve"]

    # 5. Repeated apply of same version is idempotent
    replay = client.post(
        f"/api/v1/devices/{dev_id}/template-apply",
        json={
            "template_version_id": data["v1"].id,
            "deployment": {"host": "10.20.30.50", "unit_id": 7},
            "expected_fingerprint": fp,
        },
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True

    # 6. Inspect GET /devices/{id}/template-configuration
    cfg = client.get(f"/api/v1/devices/{dev_id}/template-configuration")
    assert cfg.status_code == 200
    cb = cfg.json()
    assert cb["configuration_applied"] is True
    assert cb["runtime_synchronized"] is False
    assert len(cb["inherited_sensors"]) == 4
    assert [s["code"] for s in cb["custom_sensors"]] == ["CHAMBER_CUST"]

    # 7. Applying a DIFFERENT published version (v3) while v1 is APPLIED is blocked (Phase F)
    v3_prev = client.post(
        f"/api/v1/devices/{dev_id}/template-preview",
        json={
            "template_version_id": data["v3_pub"].id,
            "deployment": {"host": "10.20.30.50", "unit_id": 7},
        },
    )
    assert v3_prev.json()["can_apply"] is False
    assert any(c["code"] == "ACTIVE_APPLIED_VERSION_EXISTS" for c in v3_prev.json()["conflicts"])


def test_register_conflict_draft_archived_cross_project_and_rbac(env):
    client, db, data = env["client"], env["db"], env["data"]

    # Add conflicting custom sensor overlapping register 2 on unit 7
    db.add(
        Sensor(
            device_id=data["pending_dev"].id,
            code="CONFLICT_REG",
            name="Conflicting Reg",
            data_type="number",
            status="ACTIVE",
            source="MANUAL",
            register_mapping_json=json.dumps(
                {
                    "protocol": "MODBUS_TCP",
                    "unit_id": 7,
                    "function_code": 3,
                    "register_address": 2,
                    "register_offset": 0,
                    "register_count": 1,
                    "data_type": "uint16",
                    "word_order": "big",
                    "byte_order": "big",
                    "scale": 1.0,
                    "offset": 0.0,
                }
            ),
        )
    )
    db.commit()

    prev_conflict = client.post(
        f"/api/v1/devices/{data['pending_dev'].id}/template-preview",
        json={
            "template_version_id": data["v1"].id,
            "deployment": {"host": "10.20.30.50", "unit_id": 7},
        },
    )
    assert prev_conflict.json()["can_apply"] is False
    assert any(c["code"] == "REGISTER_OVERLAP" for c in prev_conflict.json()["conflicts"])

    # Draft version rejected
    draft_p = client.post(
        "/api/v1/devices/from-template/preview",
        json={
            "gateway_id": data["gw_a1"].id,
            "template_version_id": data["v2_draft"].id,
            "code": "DRAFT-DEV",
            "name": "Draft Device",
            "deployment": {"host": "10.0.0.1", "unit_id": 5},
        },
    )
    assert draft_p.json()["can_apply"] is False
    assert any(c["code"] == "VERSION_NOT_PUBLISHED" for c in draft_p.json()["conflicts"])

    # Archived template rejected
    arch_p = client.post(
        "/api/v1/devices/from-template/preview",
        json={
            "gateway_id": data["gw_a1"].id,
            "template_version_id": data["arch_v"].id,
            "code": "ARCH-DEV",
            "name": "Archived Device",
            "deployment": {"host": "10.0.0.1", "unit_id": 5},
        },
    )
    assert arch_p.json()["can_apply"] is False
    assert any(c["code"] == "TEMPLATE_ARCHIVED" for c in arch_p.json()["conflicts"])

    # Cross-project gateway rejected
    xp = client.post(
        "/api/v1/devices/from-template/preview",
        json={
            "gateway_id": data["gw_a2"].id,
            "template_version_id": data["v1"].id,
            "code": "XP-DEV",
            "name": "Cross Project",
            "deployment": {"host": "10.0.0.1", "unit_id": 5},
        },
    )
    assert xp.json()["can_apply"] is False
    assert any(c["code"] == "CROSS_PROJECT_ASSIGNMENT" for c in xp.json()["conflicts"])

    # Operator can preview & read configuration, CANNOT create/apply
    _use_actor(data["op_a"], org_id=data["org_a"].id, tenant_id=data["ten_a"].id)
    assert client.get(f"/api/v1/devices/{data['pending_dev'].id}/template-configuration").status_code == 200
    assert client.post(
        "/api/v1/devices/from-template",
        json={
            "gateway_id": data["gw_a1"].id,
            "template_version_id": data["v1"].id,
            "code": "OP-DENY",
            "name": "Operator Denied",
            "deployment": {"host": "10.0.0.1", "unit_id": 5},
        },
    ).status_code == 403
    assert client.post(
        f"/api/v1/devices/{data['pending_dev'].id}/template-apply",
        json={
            "template_version_id": data["v1"].id,
            "expected_fingerprint": "0" * 64,
        },
    ).status_code == 403

    # Viewer denied even on read
    _use_actor(data["viewer_a"], org_id=data["org_a"].id, tenant_id=data["ten_a"].id)
    assert client.get(f"/api/v1/devices/{data['pending_dev'].id}/template-configuration").status_code == 403

    # Cross-org returns 404
    _use_actor(data["admin_b"], org_id=data["org_b"].id)
    assert client.get(f"/api/v1/devices/{data['pending_dev'].id}/template-configuration").status_code == 404
    assert client.post(
        "/api/v1/devices/from-template/preview",
        json={
            "gateway_id": data["gw_a1"].id,
            "template_version_id": data["v1"].id,
            "code": "LEAK",
            "name": "Leak Device",
        },
    ).status_code == 404


def test_transaction_rollback_and_license_enforcement(env):
    client, db, data = env["client"], env["db"], env["data"]

    prev = client.post(
        "/api/v1/devices/from-template/preview",
        json={
            "gateway_id": data["gw_a1"].id,
            "template_version_id": data["v1"].id,
            "code": "ROLL-01",
            "name": "Rollback Device",
            "deployment": {"host": "10.20.30.99", "unit_id": 9},
        },
    ).json()

    # Simulate partial failure inside transaction -> EVERYTHING rolls back cleanly!
    with patch(
        "app.modules.device_templates.services.inheritance_engine.record_template_audit",
        side_effect=IntegrityError("INSERT", {}, Exception("simulated audit failure")),
    ):
        fail_res = client.post(
            "/api/v1/devices/from-template",
            json={
                "gateway_id": data["gw_a1"].id,
                "template_version_id": data["v1"].id,
                "code": "ROLL-01",
                "name": "Rollback Device",
                "deployment": {"host": "10.20.30.99", "unit_id": 9},
                "expected_fingerprint": prev["configuration_fingerprint"],
            },
        )
    assert fail_res.status_code == 409
    assert db.scalar(select(Device.id).where(Device.code == "ROLL-01")) is None

    # License limit enforcement blocks creation
    with patch(
        "app.modules.device_templates.services.inheritance_engine.license_policy.ensure_capacity",
        side_effect=HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Device license limit reached."),
    ):
        lic_res = client.post(
            "/api/v1/devices/from-template",
            json={
                "gateway_id": data["gw_a1"].id,
                "template_version_id": data["v1"].id,
                "code": "LIC-01",
                "name": "License Blocked",
                "deployment": {"host": "10.20.30.99", "unit_id": 9},
            },
        )
    assert lic_res.status_code == 403
    assert db.scalar(select(Device.id).where(Device.code == "LIC-01")) is None


def test_additive_alembic_migration_upgrade_and_downgrade():
    mig_path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "20261227_phase5a3_2e_template_inheritance.py"
    )
    spec = importlib.util.spec_from_file_location("mig_5a3_2e", str(mig_path))
    assert spec is not None and spec.loader is not None
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    assert mig.revision == "20261227_5a3_2e_inh"
    assert mig.down_revision == "20261226_5a3_2_tpl"

    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id CHAR(36) PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE device_template_versions (id CHAR(36) PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE device_template_sensors (id CHAR(36) PRIMARY KEY)"))
        conn.execute(
            text(
                """
                CREATE TABLE device_template_assignments (
                    id CHAR(36) PRIMARY KEY,
                    device_id CHAR(36) NOT NULL,
                    template_version_id CHAR(36) NOT NULL,
                    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE sensors (
                    id CHAR(36) PRIMARY KEY,
                    device_id CHAR(36) NOT NULL,
                    code VARCHAR(20) NOT NULL
                )
                """
            )
        )
        conn.execute(
            text("INSERT INTO device_template_assignments (id, device_id, template_version_id) VALUES ('a1','d1','v1')")
        )
        conn.execute(text("INSERT INTO sensors (id, device_id, code) VALUES ('s1','d1','TEMP')"))

        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig.upgrade()

        insp = inspect(conn)
        assign_cols = {c["name"] for c in insp.get_columns("device_template_assignments")}
        sensor_cols = {c["name"] for c in insp.get_columns("sensors")}
        assert {
            "application_status",
            "applied_at",
            "applied_by",
            "configuration_fingerprint",
            "applied_summary_json",
            "idempotency_key",
        }.issubset(assign_cols)
        assert {"source", "template_version_id", "template_sensor_id"}.issubset(sensor_cols)

        # Existing rows preserved with safe defaults
        row_a = conn.execute(text("SELECT application_status FROM device_template_assignments WHERE id='a1'")).scalar()
        row_s = conn.execute(text("SELECT source FROM sensors WHERE id='s1'")).scalar()
        assert row_a == "ASSIGNED_ONLY"
        assert row_s == "MANUAL"

        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig.downgrade()

        insp2 = inspect(conn)
        assert "application_status" not in {c["name"] for c in insp2.get_columns("device_template_assignments")}
        assert "source" not in {c["name"] for c in insp2.get_columns("sensors")}
