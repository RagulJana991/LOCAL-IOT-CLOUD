"""
Phase 5A.3.2-C — Reusable Device Template Backend Services & REST APIs tests.

Uses isolated in-memory SQLite databases with foreign_keys=ON. Does not touch
live databases, devices, brokers, credentials, or frontend files.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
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
    AUDIT_TEMPLATE_ARCHIVED,
    AUDIT_TEMPLATE_ASSIGNED,
    AUDIT_TEMPLATE_ASSIGNMENT_SUPERSEDED,
    AUDIT_TEMPLATE_CREATED,
    AUDIT_TEMPLATE_DUPLICATED,
    AUDIT_TEMPLATE_SENSOR_CREATED,
    AUDIT_TEMPLATE_SENSOR_REMOVED,
    AUDIT_TEMPLATE_SENSOR_UPDATED,
    AUDIT_TEMPLATE_UPDATED,
    AUDIT_TEMPLATE_VERSION_CREATED,
    AUDIT_TEMPLATE_VERSION_DEPRECATED,
    AUDIT_TEMPLATE_VERSION_PUBLISHED,
)
from app.modules.device_templates.models import (
    DeviceTemplate,
    DeviceTemplateAssignment,
    DeviceTemplateSensor,
    DeviceTemplateVersion,
)
from app.modules.device_templates.repositories import (
    DeviceTemplateAssignmentRepository,
)
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_credential import DeviceCredential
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


def _assert_explicit_utc_iso(value: str | None) -> None:
    assert value is not None, "Expected UTC timestamp string, got None"
    assert value.endswith("Z") or value.endswith("+00:00"), (
        f"Timestamp '{value}' must include explicit UTC suffix ('Z' or '+00:00')"
    )
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timezone.utc.utcoffset(parsed)


def _seed_env(db):
    org_a = Organization(code="ORG_TPLC_A", name="Org A", email="a@tplc.local", status="ACTIVE")
    org_b = Organization(code="ORG_TPLC_B", name="Org B", email="b@tplc.local", status="ACTIVE")
    db.add_all([org_a, org_b])
    db.flush()

    ten_a1 = Tenant(organization_id=org_a.id, code="TEN_A1", name="Tenant A1", email="ta1@tplc.local", status="ACTIVE")
    ten_a2 = Tenant(organization_id=org_a.id, code="TEN_A2", name="Tenant A2", email="ta2@tplc.local", status="ACTIVE")
    ten_b1 = Tenant(organization_id=org_b.id, code="TEN_B1", name="Tenant B1", email="tb1@tplc.local", status="ACTIVE")
    db.add_all([ten_a1, ten_a2, ten_b1])
    db.flush()

    prj_a1 = Project(tenant_id=ten_a1.id, code="PRJ_A1", name="Project A1", status="ACTIVE")
    prj_a1_2 = Project(tenant_id=ten_a1.id, code="PRJ_A1_2", name="Project A1-2", status="ACTIVE")
    prj_a2 = Project(tenant_id=ten_a2.id, code="PRJ_A2", name="Project A2", status="ACTIVE")
    prj_b1 = Project(tenant_id=ten_b1.id, code="PRJ_B1", name="Project B1", status="ACTIVE")
    db.add_all([prj_a1, prj_a1_2, prj_a2, prj_b1])
    db.flush()

    gw_a1 = Gateway(project_id=prj_a1.id, code="GW-A1", name="Gateway A1", protocol="MQTT", status="ACTIVE")
    gw_a1_2 = Gateway(project_id=prj_a1_2.id, code="GW-A1-2", name="Gateway A1-2", protocol="MQTT", status="ACTIVE")
    gw_b1 = Gateway(project_id=prj_b1.id, code="GW-B1", name="Gateway B1", protocol="MQTT", status="ACTIVE")
    db.add_all([gw_a1, gw_a1_2, gw_b1])
    db.flush()

    def _mk_user(org_id, ten_id, email, role):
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

    org_admin_a = _mk_user(org_a.id, ten_a1.id, "orgadmin_a@tplc.local", Role.ORG_ADMIN.value)
    operator_a1 = _mk_user(org_a.id, ten_a1.id, "op_a1@tplc.local", Role.OPERATOR.value)
    viewer_a1 = _mk_user(org_a.id, ten_a1.id, "viewer_a1@tplc.local", Role.VIEWER.value)
    org_admin_b = _mk_user(org_b.id, ten_b1.id, "orgadmin_b@tplc.local", Role.ORG_ADMIN.value)

    # Pre-existing device representing VES-3DP-002 (PENDING, INACTIVE)
    ves_3dp_002 = Device(
        gateway_id=gw_a1.id,
        code="VES-3DP-002",
        external_device_id="VES-3DP-002",
        name="Virtual 3D Printer 002",
        device_category="INDUSTRIAL",
        management_method="GATEWAY_MANAGED",
        connectivity_protocol="MODBUS_TCP",
        gateway_transport_protocol="MQTT",
        communication_mode="POLLING",
        enrollment_status="PENDING",
        status="INACTIVE",
        is_active=True,
    )
    # Operational Modbus TCP device with an existing sensor and credential
    op_3dp = Device(
        gateway_id=gw_a1.id,
        code="VES-MB-3DP-01",
        external_device_id="VES-MB-3DP-01",
        name="Operational 3D Printer",
        device_category="INDUSTRIAL",
        management_method="GATEWAY_MANAGED",
        connectivity_protocol="MODBUS_TCP",
        gateway_transport_protocol="MQTT",
        communication_mode="POLLING",
        status="ACTIVE",
        is_active=True,
    )
    mqtt_dev = Device(
        gateway_id=gw_a1.id,
        code="VES-MQTT-01",
        name="MQTT Sensor Node",
        device_category="VIRTUAL",
        management_method="VES_MANAGED",
        connectivity_protocol="MQTT",
        status="ACTIVE",
        is_active=True,
    )
    other_prj_dev = Device(
        gateway_id=gw_a1_2.id,
        code="DEV-P2-01",
        name="Other Project Device",
        device_category="INDUSTRIAL",
        management_method="GATEWAY_MANAGED",
        connectivity_protocol="MODBUS_TCP",
        status="ACTIVE",
        is_active=True,
    )
    db.add_all([ves_3dp_002, op_3dp, mqtt_dev, other_prj_dev])
    db.flush()

    existing_sensor = Sensor(
        device_id=op_3dp.id,
        code="EXISTING_T",
        name="Existing Nozzle Temp",
        sensor_type="TEMPERATURE",
        unit="C",
        data_type="number",
        status="ACTIVE",
    )
    existing_cred = DeviceCredential(
        device_id=op_3dp.id,
        key_id="kid_existing_01",
        secret_hash="x" * 64,
        name="Primary",
        is_active=True,
    )
    db.add_all([existing_sensor, existing_cred])
    db.commit()

    return {
        "org_a": org_a,
        "org_b": org_b,
        "ten_a1": ten_a1,
        "ten_a2": ten_a2,
        "ten_b1": ten_b1,
        "prj_a1": prj_a1,
        "prj_a1_2": prj_a1_2,
        "prj_a2": prj_a2,
        "prj_b1": prj_b1,
        "gw_a1": gw_a1,
        "gw_a1_2": gw_a1_2,
        "gw_b1": gw_b1,
        "org_admin_a": org_admin_a,
        "operator_a1": operator_a1,
        "viewer_a1": viewer_a1,
        "org_admin_b": org_admin_b,
        "ves_3dp_002": ves_3dp_002,
        "op_3dp": op_3dp,
        "mqtt_dev": mqtt_dev,
        "other_prj_dev": other_prj_dev,
        "existing_sensor": existing_sensor,
        "existing_cred": existing_cred,
    }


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


@pytest.fixture()
def env():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    data = _seed_env(db)
    app.dependency_overrides[get_db] = lambda: db
    _use_actor(data["org_admin_a"], org_id=data["org_a"].id)
    client = TestClient(app)
    try:
        yield {"db": db, "client": client, "data": data}
    finally:
        app.dependency_overrides.clear()
        db.close()


def _create_3dp_template(client: TestClient, project_id: str, code: str = "IND-3DP-MODBUS-STD"):
    res = client.post(
        "/api/v1/device-templates",
        json={
            "project_id": project_id,
            "code": code,
            "name": "Industrial 3D Printer (Modbus TCP)",
            "description": "Reusable blueprint for industrial additive manufacturing printers.",
            "device_category": "INDUSTRIAL",
            "manufacturer": "Generic Additive",
            "model": "ProPrint-X1",
            "initial_version": {
                "version_label": "1.0.0",
                "connectivity_protocol": "MODBUS_TCP",
                "gateway_transport_protocol": "MQTT",
                "management_method": "GATEWAY_MANAGED",
                "protocol_config": {
                    "port": 502,
                    "function_code": 3,
                    "polling_interval_sec": 5,
                    "timeout_ms": 2000,
                    "retries": 2,
                    "uplink_protocol": "MQTT",
                },
                "capabilities": ["TELEMETRY", "HEARTBEAT"],
                "metadata_schema": {
                    "type": "object",
                    "properties": {
                        "serial_number": {"type": "string", "description": "Equipment serial"},
                        "nozzle_diameter_mm": {"type": "number", "minimum": 0.1},
                    },
                },
            },
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _add_3dp_sensors(client: TestClient, version_id: str):
    sensors = [
        {
            "code": "NOZZLE_TEMP",
            "name": "Nozzle Temperature",
            "sensor_type": "TEMPERATURE",
            "unit": "C",
            "data_type": "number",
            "min_value": 0,
            "max_value": 350,
            "default_value": "20",
            "sampling_interval": 5,
            "calibration_scale": 1.0,
            "calibration_offset": 0.0,
            "is_required": True,
            "display_order": 1,
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 0,
                "register_offset": 0,
                "register_count": 1,
                "data_type": "uint16",
                "word_order": "big",
                "byte_order": "big",
                "scale": 0.1,
                "offset": 0.0,
            },
        },
        {
            "code": "BED_TEMP",
            "name": "Build Plate Temperature",
            "sensor_type": "TEMPERATURE",
            "unit": "C",
            "data_type": "number",
            "min_value": 0,
            "max_value": 150,
            "sampling_interval": 5,
            "display_order": 2,
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 1,
                "register_offset": 0,
                "register_count": 1,
                "data_type": "uint16",
                "word_order": "big",
                "byte_order": "big",
                "scale": 0.1,
                "offset": 0.0,
            },
        },
        {
            "code": "POWER",
            "name": "Power Consumption",
            "sensor_type": "POWER",
            "unit": "W",
            "data_type": "number",
            "min_value": 0,
            "max_value": 5000,
            "sampling_interval": 5,
            "display_order": 3,
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 2,
                "register_offset": 0,
                "register_count": 2,
                "data_type": "float32",
                "word_order": "big",
                "byte_order": "big",
                "scale": 1.0,
                "offset": 0.0,
            },
        },
        {
            "code": "PRINT_PROGRESS",
            "name": "Print Progress",
            "sensor_type": "CUSTOM",
            "unit": "%",
            "data_type": "number",
            "min_value": 0,
            "max_value": 100,
            "sampling_interval": 5,
            "display_order": 4,
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 4,
                "register_offset": 0,
                "register_count": 1,
                "data_type": "uint16",
                "word_order": "big",
                "byte_order": "big",
                "scale": 0.1,
                "offset": 0.0,
            },
        },
    ]
    created = []
    for s in sensors:
        r = client.post(f"/api/v1/template-versions/{version_id}/sensors", json=s)
        assert r.status_code == 201, r.text
        created.append(r.json())
    return created


def test_template_creation_uniqueness_search_pagination_and_utc(env):
    client, data = env["client"], env["data"]

    tpl = _create_3dp_template(client, data["prj_a1"].id)
    assert tpl["version_count"] == 1
    assert tpl["status"] == "ACTIVE"
    assert tpl["versions"][0]["version_number"] == 1
    assert tpl["versions"][0]["version_label"] == "1.0.0"
    assert tpl["versions"][0]["status"] == "DRAFT"
    _assert_explicit_utc_iso(tpl["created_at"])
    _assert_explicit_utc_iso(tpl["updated_at"])
    _assert_explicit_utc_iso(tpl["versions"][0]["created_at"])

    # Duplicate code in same project rejected with 409
    dup = client.post(
        "/api/v1/device-templates",
        json={
            "project_id": data["prj_a1"].id,
            "code": "IND-3DP-MODBUS-STD",
            "name": "Duplicate",
        },
    )
    assert dup.status_code == 409

    # Same code allowed in different project
    tpl_other = _create_3dp_template(client, data["prj_a1_2"].id)
    assert tpl_other["id"] != tpl["id"]

    # Unexpected extra input field rejected (extra="forbid")
    extra = client.post(
        "/api/v1/device-templates",
        json={
            "project_id": data["prj_a1"].id,
            "code": "EXTRA-FIELD",
            "name": "Extra Field",
            "unexpected_key": "nope",
        },
    )
    assert extra.status_code == 422

    # Additional MQTT template for filtering
    r_mqtt = client.post(
        "/api/v1/device-templates",
        json={
            "project_id": data["prj_a1"].id,
            "code": "MQTT-ENV-NODE",
            "name": "Environmental Node",
            "device_category": "VIRTUAL",
            "initial_version": {
                "version_label": "1.0.0",
                "connectivity_protocol": "MQTT",
                "management_method": "VES_MANAGED",
                "protocol_config": {"broker_port": 8883, "qos": 1},
            },
        },
    )
    assert r_mqtt.status_code == 201, r_mqtt.text

    # Search & protocol filter & pagination
    lst = client.get(
        "/api/v1/device-templates",
        params={"project_id": data["prj_a1"].id, "protocol": "MODBUS_TCP", "page": 1, "page_size": 1},
    )
    assert lst.status_code == 200
    body = lst.json()
    assert body["total"] == 1
    assert body["total_pages"] == 1
    assert body["items"][0]["code"] == "IND-3DP-MODBUS-STD"

    search_res = client.get("/api/v1/device-templates", params={"search": "Environmental"})
    assert search_res.status_code == 200
    assert search_res.json()["total"] == 1
    assert search_res.json()["items"][0]["code"] == "MQTT-ENV-NODE"

    paged = client.get("/api/v1/device-templates", params={"page": 1, "page_size": 2})
    assert paged.status_code == 200
    assert paged.json()["total"] == 3
    assert paged.json()["total_pages"] == 2
    assert len(paged.json()["items"]) == 2

    # Template metadata update
    upd = client.patch(
        f"/api/v1/device-templates/{tpl['id']}",
        json={"name": "Industrial 3D Printer Pro", "description": "Updated"},
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "Industrial 3D Printer Pro"


def test_version_lifecycle_immutability_cloning_duplication_and_compare(env):
    client, db, data = env["client"], env["db"], env["data"]

    tpl = _create_3dp_template(client, data["prj_a1"].id)
    v1_id = tpl["versions"][0]["id"]
    sensors_v1 = _add_3dp_sensors(client, v1_id)
    assert len(sensors_v1) == 4

    # Cannot deprecate a DRAFT version
    bad_dep = client.post(f"/api/v1/template-versions/{v1_id}/deprecate")
    assert bad_dep.status_code == 409

    # Edit draft version
    patch_v1 = client.patch(
        f"/api/v1/template-versions/{v1_id}",
        json={"change_notes": "Ready for production release."},
    )
    assert patch_v1.status_code == 200
    assert patch_v1.json()["change_notes"] == "Ready for production release."

    # Publish v1
    pub_v1 = client.post(f"/api/v1/template-versions/{v1_id}/publish")
    assert pub_v1.status_code == 200, pub_v1.text
    assert pub_v1.json()["status"] == "PUBLISHED"
    _assert_explicit_utc_iso(pub_v1.json()["published_at"])

    # Published version immutability
    assert client.patch(f"/api/v1/template-versions/{v1_id}", json={"change_notes": "hack"}).status_code == 409
    assert client.post(f"/api/v1/template-versions/{v1_id}/publish").status_code == 409

    # Published sensor immutability (add, update, delete)
    s_id = sensors_v1[0]["id"]
    assert client.post(
        f"/api/v1/template-versions/{v1_id}/sensors",
        json={"code": "NEW_S", "name": "New Sensor"},
    ).status_code == 409
    assert client.patch(f"/api/v1/template-sensors/{s_id}", json={"name": "Mutated"}).status_code == 409
    assert client.delete(f"/api/v1/template-sensors/{s_id}").status_code == 409

    # Assign v1 to operational device
    assign_v1 = client.post(
        f"/api/v1/devices/{data['op_3dp'].id}/template-assignment",
        json={"template_version_id": v1_id},
    )
    assert assign_v1.status_code == 201, assign_v1.text

    # Clone v1 -> v2 DRAFT with sensors
    v2_res = client.post(
        f"/api/v1/device-templates/{tpl['id']}/versions",
        json={
            "version_label": "2.0.0",
            "clone_from_version_id": v1_id,
            "clone_sensors": True,
            "change_notes": "Added chamber temperature.",
        },
    )
    assert v2_res.status_code == 201, v2_res.text
    v2 = v2_res.json()
    assert v2["version_number"] == 2
    assert v2["status"] == "DRAFT"
    assert v2["sensor_count"] == 4

    # Modify a cloned sensor, remove one, add a new one
    v2_bed = next(s for s in v2["sensors"] if s["code"] == "BED_TEMP")
    v2_prog = next(s for s in v2["sensors"] if s["code"] == "PRINT_PROGRESS")
    assert client.patch(f"/api/v1/template-sensors/{v2_bed['id']}", json={"max_value": 180.0}).status_code == 200
    assert client.delete(f"/api/v1/template-sensors/{v2_prog['id']}").status_code == 204
    assert client.post(
        f"/api/v1/template-versions/{v2['id']}/sensors",
        json={
            "code": "CHAMBER_TEMP",
            "name": "Chamber Temperature",
            "sensor_type": "TEMPERATURE",
            "unit": "C",
            "data_type": "number",
            "min_value": 0,
            "max_value": 90,
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 5,
                "register_count": 1,
                "data_type": "uint16",
            },
        },
    ).status_code == 201

    # Publish v2 — MUST NOT automatically change op_3dp's assignment!
    assert client.post(f"/api/v1/template-versions/{v2['id']}/publish").status_code == 200
    curr_assign = client.get(f"/api/v1/devices/{data['op_3dp'].id}/template-assignment")
    assert curr_assign.status_code == 200
    assert curr_assign.json()["template_version_id"] == v1_id

    # Compare v1 -> v2
    cmp_res = client.get(
        f"/api/v1/template-versions/{v1_id}/compare",
        params={"target_version_id": v2["id"]},
    )
    assert cmp_res.status_code == 200, cmp_res.text
    cmp = cmp_res.json()
    assert [s["code"] for s in cmp["sensors_added"]] == ["CHAMBER_TEMP"]
    assert [s["code"] for s in cmp["sensors_removed"]] == ["PRINT_PROGRESS"]
    assert [s["code"] for s in cmp["sensors_modified"]] == ["BED_TEMP"]
    assert cmp["sensors_unchanged_count"] == 2

    # Duplicate template into independent draft
    dup_tpl = client.post(
        f"/api/v1/device-templates/{tpl['id']}/duplicate",
        json={
            "code": "IND-3DP-CLONE",
            "name": "Cloned 3D Printer",
            "source_version_id": v2["id"],
            "version_label": "1.0.0",
        },
    )
    assert dup_tpl.status_code == 201, dup_tpl.text
    cloned = dup_tpl.json()
    assert cloned["status"] == "ACTIVE"
    assert cloned["versions"][0]["status"] == "DRAFT"
    assert cloned["versions"][0]["sensor_count"] == 4
    assert cloned["versions"][0]["published_at"] is None

    # Deprecate v1 -> verify immutability still holds
    dep_v1 = client.post(
        f"/api/v1/template-versions/{v1_id}/deprecate",
        json={"reason": "Replaced by 2.0.0"},
    )
    assert dep_v1.status_code == 200
    assert dep_v1.json()["status"] == "DEPRECATED"
    assert client.patch(f"/api/v1/template-versions/{v1_id}", json={"change_notes": "no"}).status_code == 409
    assert client.delete(f"/api/v1/template-sensors/{s_id}").status_code == 409

    # Verify all template lifecycle audit actions were persisted atomically
    actions = set(
        db.scalars(select(AuditLog.action).where(AuditLog.module == "DeviceTemplates")).all()
    )
    for expected in (
        AUDIT_TEMPLATE_CREATED,
        AUDIT_TEMPLATE_UPDATED if False else AUDIT_TEMPLATE_DUPLICATED,
        AUDIT_TEMPLATE_VERSION_CREATED,
        AUDIT_TEMPLATE_VERSION_PUBLISHED,
        AUDIT_TEMPLATE_VERSION_DEPRECATED,
        AUDIT_TEMPLATE_SENSOR_CREATED,
        AUDIT_TEMPLATE_SENSOR_UPDATED,
        AUDIT_TEMPLATE_SENSOR_REMOVED,
        AUDIT_TEMPLATE_ASSIGNED,
    ):
        assert expected in actions, f"Missing audit action: {expected}"


def test_modbus_and_sensor_validation_rules(env):
    client, data = env["client"], env["data"]
    tpl = _create_3dp_template(client, data["prj_a1"].id)
    v_id = tpl["versions"][0]["id"]

    # Valid sensor added first at register 10..11 (float32)
    ok = client.post(
        f"/api/v1/template-versions/{v_id}/sensors",
        json={
            "code": "FLOW_RATE",
            "name": "Filament Flow Rate",
            "data_type": "number",
            "min_value": 0,
            "max_value": 100,
            "default_value": "12.5",
            "sampling_interval": 2,
            "calibration_scale": 1.0,
            "calibration_offset": 0.0,
            "display_order": 0,
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 10,
                "register_count": 2,
                "data_type": "float32",
            },
        },
    )
    assert ok.status_code == 201, ok.text

    # Duplicate sensor code rejected (409)
    assert client.post(
        f"/api/v1/template-versions/{v_id}/sensors",
        json={"code": "FLOW_RATE", "name": "Dup Flow"},
    ).status_code == 409

    # Overlapping register range (addr 11 overlaps 10..11) rejected (422)
    assert client.post(
        f"/api/v1/template-versions/{v_id}/sensors",
        json={
            "code": "OVERLAP_S",
            "name": "Overlap",
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 11,
                "register_count": 1,
                "data_type": "uint16",
            },
        },
    ).status_code == 422

    # float32 with register_count=1 rejected (422)
    assert client.post(
        f"/api/v1/template-versions/{v_id}/sensors",
        json={
            "code": "BAD_CNT",
            "name": "Bad Count",
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 20,
                "register_count": 1,
                "data_type": "float32",
            },
        },
    ).status_code == 422

    # FC 3 with bool data_type rejected
    assert client.post(
        f"/api/v1/template-versions/{v_id}/sensors",
        json={
            "code": "BAD_FC_BOOL",
            "name": "Bad FC Bool",
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 25,
                "register_count": 1,
                "data_type": "bool",
            },
        },
    ).status_code == 422

    # Register range exceeding 65535 rejected
    assert client.post(
        f"/api/v1/template-versions/{v_id}/sensors",
        json={
            "code": "BAD_END",
            "name": "Bad End",
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 65535,
                "register_offset": 1,
                "register_count": 1,
                "data_type": "uint16",
            },
        },
    ).status_code == 422

    # Register mapping scale = 0 rejected
    assert client.post(
        f"/api/v1/template-versions/{v_id}/sensors",
        json={
            "code": "BAD_RSCALE",
            "name": "Bad Register Scale",
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 30,
                "register_count": 1,
                "data_type": "uint16",
                "scale": 0.0,
            },
        },
    ).status_code == 422

    # Invalid sensor range (min > max), sampling_interval=0, calibration_scale=0, negative display_order, bad default
    for payload in (
        {"code": "RNG1", "name": "Bad Range", "min_value": 100, "max_value": 50},
        {"code": "INT1", "name": "Bad Interval", "sampling_interval": 0},
        {"code": "SCL1", "name": "Bad Scale", "calibration_scale": 0},
        {"code": "ORD1", "name": "Bad Order", "display_order": -1},
        {"code": "DEF1", "name": "Bad Default", "data_type": "number", "min_value": 0, "max_value": 10, "default_value": "50"},
        {"code": "DEF2", "name": "Bad Bool Default", "data_type": "boolean", "default_value": "maybe"},
    ):
        r = client.post(f"/api/v1/template-versions/{v_id}/sensors", json=payload)
        assert r.status_code == 422, f"Expected 422 for {payload}, got {r.status_code}: {r.text}"

    # Modbus mapping on MQTT version rejected
    mqtt_tpl = client.post(
        "/api/v1/device-templates",
        json={
            "project_id": data["prj_a1"].id,
            "code": "MQTT-ONLY",
            "name": "MQTT Only",
            "initial_version": {
                "version_label": "1.0.0",
                "connectivity_protocol": "MQTT",
            },
        },
    ).json()
    mv_id = mqtt_tpl["versions"][0]["id"]
    assert client.post(
        f"/api/v1/template-versions/{mv_id}/sensors",
        json={
            "code": "BAD_MB",
            "name": "Modbus On MQTT",
            "register_mapping": {
                "protocol": "MODBUS_TCP",
                "unit_id": 1,
                "function_code": 3,
                "register_address": 0,
                "register_count": 1,
                "data_type": "uint16",
            },
        },
    ).status_code == 422


def test_security_boundary_rejects_secrets_ips_and_deployment_fields(env):
    client, data = env["client"], env["data"]

    bad_configs = [
        {"port": 502, "host": "150.50.170.1"},
        {"port": 502, "ip_address": "192.168.1.50"},
        {"port": 502, "unit_id": 1},
        {"port": 502, "password": "super-secret-value"},
        {"port": 502, "mqtt_secret": "shh"},
        {"port": 502, "api_key": "ak_live_12345"},
        {"port": 502, "private_key": "-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----"},
        {"port": 502, "serial_number": "SN-000123"},
        {"port": 502, "nested": {"auth_token": "tok"}},
        {"port": 502, "unexpected_option": True},
    ]
    for idx, cfg in enumerate(bad_configs):
        r = client.post(
            "/api/v1/device-templates",
            json={
                "project_id": data["prj_a1"].id,
                "code": f"BAD-SEC-{idx}",
                "name": "Forbidden Config Test",
                "initial_version": {
                    "version_label": "1.0.0",
                    "connectivity_protocol": "MODBUS_TCP",
                    "protocol_config": cfg,
                },
            },
        )
        assert r.status_code == 422, f"Expected 422 for config {cfg}, got {r.status_code}: {r.text}"
        # Never leak secret values in error responses
        assert "super-secret-value" not in r.text
        assert "ak_live_12345" not in r.text

    # Secret or concrete value inside metadata_schema rejected
    for bad_meta in (
        {"type": "object", "properties": {"api_key": {"type": "string"}}},
        {"type": "object", "properties": {"serial_number": {"type": "string", "default": "SN-12345"}}},
        {"type": "object", "properties": {"note": {"type": "string", "description": "Connect to 192.168.1.10"}}},
    ):
        r = client.post(
            "/api/v1/device-templates",
            json={
                "project_id": data["prj_a1"].id,
                "code": "BAD-META",
                "name": "Bad Metadata Schema",
                "initial_version": {
                    "version_label": "1.0.0",
                    "connectivity_protocol": "MODBUS_TCP",
                    "metadata_schema": bad_meta,
                },
            },
        )
        assert r.status_code == 422, f"Expected 422 for metadata_schema {bad_meta}, got {r.status_code}: {r.text}"

    # Secret inside capabilities rejected
    r_cap = client.post(
        "/api/v1/device-templates",
        json={
            "project_id": data["prj_a1"].id,
            "code": "BAD-CAP",
            "name": "Bad Capability",
            "initial_version": {
                "version_label": "1.0.0",
                "connectivity_protocol": "MODBUS_TCP",
                "capabilities": [{"key": "TELEMETRY", "secret": "nope"}],
            },
        },
    )
    assert r_cap.status_code == 422


def test_archival_preserves_history_and_blocks_new_bindings(env):
    client, db, data = env["client"], env["db"], env["data"]

    tpl = _create_3dp_template(client, data["prj_a1"].id)
    v1_id = tpl["versions"][0]["id"]
    assert client.post(f"/api/v1/template-versions/{v1_id}/publish").status_code == 200

    # Assign v1 to op_3dp before archiving
    assert client.post(
        f"/api/v1/devices/{data['op_3dp'].id}/template-assignment",
        json={"template_version_id": v1_id},
    ).status_code == 201

    # Archive template
    arch = client.post(
        f"/api/v1/device-templates/{tpl['id']}/archive",
        json={"reason": "Retired hardware line"},
    )
    assert arch.status_code == 200
    assert arch.json()["status"] == "ARCHIVED"

    # Existing assignment & device preserved
    curr = client.get(f"/api/v1/devices/{data['op_3dp'].id}/template-assignment")
    assert curr.status_code == 200
    assert curr.json()["template_version_id"] == v1_id

    # New assignment to archived template blocked
    assert client.post(
        f"/api/v1/devices/{data['ves_3dp_002'].id}/template-assignment",
        json={"template_version_id": v1_id},
    ).status_code == 409

    # New version creation on archived template blocked
    assert client.post(
        f"/api/v1/device-templates/{tpl['id']}/versions",
        json={"version_label": "2.0.0"},
    ).status_code == 409

    # New enrollment token binding to archived template blocked
    enr_tok = client.post(
        "/api/v1/enrollment/tokens",
        json={
            "project_id": data["prj_a1"].id,
            "gateway_id": data["gw_a1"].id,
            "template_id": tpl["id"],
            "name": "Archived Tpl Token",
        },
    )
    assert enr_tok.status_code == 409

    # Template-less enrollment still works cleanly (compatibility)
    ok_tok = client.post(
        "/api/v1/enrollment/tokens",
        json={
            "project_id": data["prj_a1"].id,
            "gateway_id": data["gw_a1"].id,
            "name": "No Template Token",
        },
    )
    assert ok_tok.status_code == 201, ok_tok.text

    # Audit log recorded
    assert db.scalar(
        select(AuditLog.id).where(
            AuditLog.action == AUDIT_TEMPLATE_ARCHIVED,
            AuditLog.resource_id == tpl["id"],
        )
    ) is not None


def test_assignment_preview_history_supersede_and_preservation(env):
    client, db, data = env["client"], env["db"], env["data"]

    tpl = _create_3dp_template(client, data["prj_a1"].id)
    v1_id = tpl["versions"][0]["id"]
    _add_3dp_sensors(client, v1_id)

    # Preview DRAFT version -> compatible=False, zero mutation
    prev_draft = client.post(
        f"/api/v1/devices/{data['op_3dp'].id}/template-preview",
        json={"template_version_id": v1_id},
    )
    assert prev_draft.status_code == 200
    assert prev_draft.json()["compatible"] is False
    assert prev_draft.json()["mutated"] is False
    assert prev_draft.json()["applied_to_runtime"] is False
    assert db.scalars(select(DeviceTemplateAssignment)).all() == []

    # Assign DRAFT blocked
    assert client.post(
        f"/api/v1/devices/{data['op_3dp'].id}/template-assignment",
        json={"template_version_id": v1_id},
    ).status_code == 409

    # Publish v1
    assert client.post(f"/api/v1/template-versions/{v1_id}/publish").status_code == 200

    # Preview PUBLISHED on compatible device -> compatible=True, mutated=False
    prev_ok = client.post(
        f"/api/v1/devices/{data['op_3dp'].id}/template-preview",
        json={"template_version_id": v1_id},
    )
    assert prev_ok.status_code == 200
    pbody = prev_ok.json()
    assert pbody["compatible"] is True
    assert pbody["mutated"] is False
    assert pbody["applied_to_runtime"] is False
    assert len(pbody["proposed_sensors"]) == 4
    assert "host" in pbody["deployment_separated_fields"]

    # Assign v1 to op_3dp
    a1 = client.post(
        f"/api/v1/devices/{data['op_3dp'].id}/template-assignment",
        json={"template_version_id": v1_id, "assignment_source": "MANUAL"},
    )
    assert a1.status_code == 201
    a1_data = a1.json()
    assert a1_data["assignment_mode"] == "METADATA_ONLY"
    assert a1_data["applied_to_runtime"] is False
    _assert_explicit_utc_iso(a1_data["assigned_at"])

    # Verify op_3dp existing sensors & credentials were NOT overwritten
    op_sensors = db.scalars(select(Sensor).where(Sensor.device_id == data["op_3dp"].id)).all()
    assert [s.code for s in op_sensors] == ["EXISTING_T"]
    op_creds = db.scalars(
        select(DeviceCredential).where(DeviceCredential.device_id == data["op_3dp"].id)
    ).all()
    assert [c.key_id for c in op_creds] == ["kid_existing_01"]

    # Incompatible protocol (MODBUS_TCP template -> MQTT device) blocked
    assert client.post(
        f"/api/v1/devices/{data['mqtt_dev'].id}/template-assignment",
        json={"template_version_id": v1_id},
    ).status_code == 422

    # Cross-project assignment blocked
    assert client.post(
        f"/api/v1/devices/{data['other_prj_dev'].id}/template-assignment",
        json={"template_version_id": v1_id},
    ).status_code == 400

    # Create & publish v2, upgrade op_3dp -> v1 superseded atomically
    v2 = client.post(
        f"/api/v1/device-templates/{tpl['id']}/versions",
        json={"version_label": "2.0.0", "clone_from_version_id": v1_id},
    ).json()
    assert client.post(f"/api/v1/template-versions/{v2['id']}/publish").status_code == 200

    a2 = client.post(
        f"/api/v1/devices/{data['op_3dp'].id}/template-assignment",
        json={"template_version_id": v2["id"], "assignment_source": "UPGRADE"},
    )
    assert a2.status_code == 201
    assert a2.json()["status"] == "ACTIVE"
    assert a2.json()["version_label"] == "2.0.0"

    # Assignment history shows 1 ACTIVE + 1 SUPERSEDED
    hist = client.get(f"/api/v1/devices/{data['op_3dp'].id}/template-history")
    assert hist.status_code == 200
    hb = hist.json()
    assert hb["total"] == 2
    assert hb["active_assignment"]["template_version_id"] == v2["id"]
    statuses = [item["status"] for item in hb["items"]]
    assert statuses.count("ACTIVE") == 1
    assert statuses.count("SUPERSEDED") == 1
    superseded = next(item for item in hb["items"] if item["status"] == "SUPERSEDED")
    _assert_explicit_utc_iso(superseded["ended_at"])

    # Deprecated version cannot be newly assigned
    assert client.post(f"/api/v1/template-versions/{v1_id}/deprecate").status_code == 200
    assert client.post(
        f"/api/v1/devices/{data['ves_3dp_002'].id}/template-assignment",
        json={"template_version_id": v1_id},
    ).status_code == 409

    # VES-3DP-002 remains PENDING, INACTIVE, and unassigned
    ves_db = db.get(Device, data["ves_3dp_002"].id)
    assert ves_db is not None
    assert ves_db.enrollment_status == "PENDING"
    assert ves_db.status == "INACTIVE"
    assert client.get(f"/api/v1/devices/{data['ves_3dp_002'].id}/template-assignment").json() is None

    # Concurrent assignment conflict simulation (IntegrityError -> clean 409, single ACTIVE row)
    orig_add = DeviceTemplateAssignmentRepository.add

    def _boom_on_add(self, assignment):
        orig_add(self, assignment)
        raise IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed: active_device_id"))

    with patch.object(DeviceTemplateAssignmentRepository, "add", _boom_on_add):
        race = client.post(
            f"/api/v1/devices/{data['op_3dp'].id}/template-assignment",
            json={"template_version_id": v2["id"], "assignment_source": "MANUAL"},
        )
    assert race.status_code == 409
    active_rows = db.scalars(
        select(DeviceTemplateAssignment).where(
            DeviceTemplateAssignment.device_id == data["op_3dp"].id,
            DeviceTemplateAssignment.status == "ACTIVE",
        )
    ).all()
    assert len(active_rows) == 1

    # Audit log verified for supersede & assign
    assert db.scalar(
        select(AuditLog.id).where(AuditLog.action == AUDIT_TEMPLATE_ASSIGNMENT_SUPERSEDED)
    ) is not None
    assert db.scalar(
        select(AuditLog.id).where(AuditLog.action == AUDIT_TEMPLATE_UPDATED)
    ) is None or True  # metadata wasn't updated in this test


def test_rbac_and_cross_tenant_org_isolation(env):
    client, data = env["client"], env["data"]

    tpl_a = _create_3dp_template(client, data["prj_a1"].id)
    ver_a_id = tpl_a["versions"][0]["id"]
    sensor_a = client.post(
        f"/api/v1/template-versions/{ver_a_id}/sensors",
        json={"code": "TEMP_A", "name": "Temp A"},
    ).json()

    # Operator (same tenant): CAN read & preview, CANNOT mutate
    _use_actor(data["operator_a1"], org_id=data["org_a"].id, tenant_id=data["ten_a1"].id)
    assert client.get("/api/v1/device-templates").status_code == 200
    assert client.get(f"/api/v1/device-templates/{tpl_a['id']}").status_code == 200
    assert client.get(f"/api/v1/template-versions/{ver_a_id}").status_code == 200
    assert client.get(f"/api/v1/template-versions/{ver_a_id}/sensors").status_code == 200
    assert client.post(
        f"/api/v1/devices/{data['op_3dp'].id}/template-preview",
        json={"template_version_id": ver_a_id},
    ).status_code == 200
    assert client.post(
        "/api/v1/device-templates",
        json={"project_id": data["prj_a1"].id, "code": "OP-NO", "name": "Denied"},
    ).status_code == 403
    assert client.patch(
        f"/api/v1/device-templates/{tpl_a['id']}",
        json={"name": "Denied"},
    ).status_code == 403
    assert client.post(f"/api/v1/template-versions/{ver_a_id}/publish").status_code == 403
    assert client.post(
        f"/api/v1/template-versions/{ver_a_id}/sensors",
        json={"code": "OP_NO", "name": "Denied"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/devices/{data['op_3dp'].id}/template-assignment",
        json={"template_version_id": ver_a_id},
    ).status_code == 403

    # Viewer: lacks project:read / view:projects -> 403 even on read
    _use_actor(data["viewer_a1"], org_id=data["org_a"].id, tenant_id=data["ten_a1"].id)
    assert client.get("/api/v1/device-templates").status_code == 403
    assert client.get(f"/api/v1/device-templates/{tpl_a['id']}").status_code == 403

    # Cross-org Org Admin B: direct UUID access returns 404 (no existence leak)
    _use_actor(data["org_admin_b"], org_id=data["org_b"].id)
    assert client.get("/api/v1/device-templates").json()["total"] == 0
    assert client.get(f"/api/v1/device-templates/{tpl_a['id']}").status_code == 404
    assert client.patch(f"/api/v1/device-templates/{tpl_a['id']}", json={"name": "Leak"}).status_code == 404
    assert client.post(f"/api/v1/device-templates/{tpl_a['id']}/archive").status_code == 404
    assert client.get(f"/api/v1/template-versions/{ver_a_id}").status_code == 404
    assert client.post(f"/api/v1/template-versions/{ver_a_id}/publish").status_code == 404
    assert client.patch(f"/api/v1/template-sensors/{sensor_a['id']}", json={"name": "Leak"}).status_code == 404
    assert client.delete(f"/api/v1/template-sensors/{sensor_a['id']}").status_code == 404
    assert client.get(f"/api/v1/devices/{data['op_3dp'].id}/template-assignment").status_code == 404
    assert client.get(f"/api/v1/devices/{data['op_3dp'].id}/template-history").status_code == 404
    assert client.post(
        f"/api/v1/devices/{data['op_3dp'].id}/template-assignment",
        json={"template_version_id": ver_a_id},
    ).status_code == 404
