"""
Phase 5A.3.1 — Device Identity & Secure Enrollment tests.

Validates:
- Scoped enrollment token creation, listing, and revocation (Admin JWT & RBAC)
- Plaintext enrollment secrets are never persisted in DB or audit logs or GET listings
- Authorized virtual test device registration (VES-3DP-002) via Authorization Bearer header
- Token rejected in URL query string or request body
- Expired, revoked, malformed, and exhausted tokens rejected
- Repeated / idempotent requests never create duplicate devices or increment used_count
- Tenant/project/gateway authorization boundaries strictly enforced
- Long external_device_id (>20 chars) safely derives a unique <=20-char device code
- Existing operational devices remain untouched
- Hard-delete cascades cleanly over enrollment tokens and records
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.mysql import CHAR as MYSQL_CHAR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.access_scope import AccessScope, get_access_scope
from app.core.auth import get_current_user
from app.core.permissions import Role
from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.modules.administration.models.audit_log import AuditLog
from app.modules.device_provisioning.models.device_enrollment import (
    DeviceEnrollment,
    DeviceEnrollmentToken,
)
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_capability import DeviceCapability
from app.modules.devices.schemas.device import DeviceCreate
from app.modules.devices.services.device_service import DeviceService
from app.modules.gateways.models.gateway import Gateway
from app.modules.organizations.models.organization import Organization
from app.modules.projects.models.project import Project
from app.modules.tenants.models.tenant import Tenant
from app.modules.users.models.user import User
from app.shared.services.hard_delete import delete_organizations_by_ids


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


def _seed_hierarchy(db):
    org_a = Organization(code="ORG_ENR_A", name="Org A", email="orga@enr.local", status="ACTIVE")
    org_b = Organization(code="ORG_ENR_B", name="Org B", email="orgb@enr.local", status="ACTIVE")
    db.add_all([org_a, org_b])
    db.flush()

    ten_a = Tenant(organization_id=org_a.id, code="TEN_ENR_A", name="Tenant A", email="tena@enr.local", status="ACTIVE")
    ten_b = Tenant(organization_id=org_b.id, code="TEN_ENR_B", name="Tenant B", email="tenb@enr.local", status="ACTIVE")
    db.add_all([ten_a, ten_b])
    db.flush()

    prj_a1 = Project(tenant_id=ten_a.id, code="PRJ_A1", name="Project A1", status="ACTIVE")
    prj_a2 = Project(tenant_id=ten_a.id, code="PRJ_A2", name="Project A2", status="ACTIVE")
    prj_b = Project(tenant_id=ten_b.id, code="PRJ_B1", name="Project B1", status="ACTIVE")
    db.add_all([prj_a1, prj_a2, prj_b])
    db.flush()

    gw_a1 = Gateway(project_id=prj_a1.id, code="VES-GW-A1", name="Gateway A1", protocol="MQTT", status="ACTIVE")
    gw_a2 = Gateway(project_id=prj_a2.id, code="VES-GW-A2", name="Gateway A2", protocol="MQTT", status="ACTIVE")
    gw_b = Gateway(project_id=prj_b.id, code="VES-GW-B1", name="Gateway B1", protocol="MQTT", status="ACTIVE")
    db.add_all([gw_a1, gw_a2, gw_b])
    db.flush()

    admin_a = User(
        organization_id=org_a.id,
        tenant_id=ten_a.id,
        first_name="Admin",
        last_name="A",
        email="admin_a@enr.local",
        password_hash="hashed",
        role=Role.ORG_ADMIN.value,
        status="ACTIVE",
        is_active=True,
    )
    db.add(admin_a)
    db.flush()

    # Pre-existing operational device that MUST stay unmodified
    existing_dev = DeviceService().create_device(
        db,
        gw_a1.id,
        DeviceCreate(
            code="VES-MB-3DP-01",
            name="Existing Modbus 3D Printer",
            device_category="INDUSTRIAL",
            management_method="GATEWAY_MANAGED",
            connectivity_protocol="MODBUS_TCP",
            gateway_transport_protocol="MQTT",
            communication_mode="POLLING",
            status="ACTIVE",
        ),
    )

    db.commit()
    return {
        "org_a": org_a,
        "org_b": org_b,
        "ten_a": ten_a,
        "ten_b": ten_b,
        "prj_a1": prj_a1,
        "prj_a2": prj_a2,
        "prj_b": prj_b,
        "gw_a1": gw_a1,
        "gw_a2": gw_a2,
        "gw_b": gw_b,
        "admin_a": admin_a,
        "existing_dev": existing_dev,
    }


def _set_admin(user_id: str, role: str, *, org_id: str | None = None, tenant_id: str | None = None, is_global: bool = False):
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=user_id,
        name="Test Admin",
        email="admin@test.local",
        role=role,
        is_active=True,
    )
    app.dependency_overrides[get_access_scope] = lambda: AccessScope(
        is_global=is_global,
        organization_id=org_id,
        tenant_id=tenant_id,
        role=role,
    )


def test_enrollment_lifecycle_idempotency_and_no_plaintext_secrets():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    seeded = _seed_hierarchy(db)
    app.dependency_overrides[get_db] = lambda: db
    _set_admin(seeded["admin_a"].id, Role.ORG_ADMIN.value, org_id=seeded["org_a"].id)
    client = TestClient(app)

    try:
        # 1. Create single-use enrollment token (Admin JWT)
        create_res = client.post(
            "/api/v1/enrollment/tokens",
            json={
                "project_id": seeded["prj_a1"].id,
                "gateway_id": seeded["gw_a1"].id,
                "name": "3DP Batch Token",
                "max_uses": 1,
                "expires_in_hours": 12,
            },
        )
        assert create_res.status_code == 201, create_res.text
        tok_data = create_res.json()
        raw_token = tok_data["enrollment_token"]
        raw_secret = raw_token.split(".", 1)[1]
        assert raw_token.startswith("liot_enr_")
        assert tok_data["status"] == "ACTIVE"
        assert tok_data["used_count"] == 0
        assert "token_hash" not in tok_data

        # 2. Verify plaintext secret is NOT stored in DB or audit logs
        db_token = db.get(DeviceEnrollmentToken, tok_data["id"])
        assert db_token is not None
        assert db_token.token_hash != raw_token
        assert db_token.token_hash != raw_secret
        assert len(db_token.token_hash) == 64

        list_res = client.get("/api/v1/enrollment/tokens")
        assert list_res.status_code == 200
        listed = list_res.json()
        assert len(listed) == 1
        assert "enrollment_token" not in listed[0]
        assert "token_hash" not in listed[0]

        # 3. Register new virtual test device VES-3DP-002 using Authorization Bearer header
        reg_payload = {
            "external_device_id": "VES-3DP-002",
            "device_name": "Virtual 3D Printer 02",
            "model": "Virtual-3DP",
            "firmware_version": "1.0.0",
            "connectivity_protocol": "MODBUS_TCP",
            "capabilities": ["TELEMETRY", "HEARTBEAT"],
        }
        reg_res = client.post(
            "/api/v1/enrollment/register",
            headers={
                "Authorization": f"Bearer {raw_token}",
                "Idempotency-Key": "ves-3dp-002-init",
            },
            json=reg_payload,
        )
        assert reg_res.status_code == 201, reg_res.text
        reg_body = reg_res.json()
        assert reg_body["external_device_id"] == "VES-3DP-002"
        assert reg_body["project_id"] == seeded["prj_a1"].id
        assert reg_body["gateway_id"] == seeded["gw_a1"].id
        assert reg_body["connectivity_protocol"] == "MODBUS_TCP"
        assert reg_body["capabilities"] == ["TELEMETRY", "HEARTBEAT"]
        assert reg_body["status"] == "PENDING"
        assert reg_body["idempotent_replay"] is False
        assert "api_key" not in reg_body
        assert "mqtt_password" not in reg_body

        # Verify persisted device, capabilities, token usage, and existing device preservation
        new_dev = db.get(Device, reg_body["device_id"])
        assert new_dev is not None
        assert new_dev.external_device_id == "VES-3DP-002"
        assert new_dev.enrollment_status == "PENDING"
        assert new_dev.status == "INACTIVE"
        assert new_dev.device_category == "INDUSTRIAL"
        assert new_dev.management_method == "GATEWAY_MANAGED"
        assert new_dev.gateway_transport_protocol == "MQTT"

        caps = db.scalars(
            select(DeviceCapability.capability_key).where(DeviceCapability.device_id == new_dev.id)
        ).all()
        assert set(caps) == {"TELEMETRY", "HEARTBEAT"}

        db.refresh(db_token)
        assert db_token.used_count == 1

        existing = db.get(Device, seeded["existing_dev"].id)
        assert existing.status == "ACTIVE"
        assert existing.external_device_id is None
        assert existing.enrollment_status is None

        # 4. Repeated request (even with max_uses=1 exhausted!) is idempotent
        replay_res = client.post(
            "/api/v1/enrollment/register",
            headers={
                "Authorization": f"Bearer {raw_token}",
                "Idempotency-Key": "ves-3dp-002-init",
            },
            json=reg_payload,
        )
        assert replay_res.status_code == 200, replay_res.text
        replay_body = replay_res.json()
        assert replay_body["idempotent_replay"] is True
        assert replay_body["device_id"] == reg_body["device_id"]
        assert replay_body["enrollment_id"] == reg_body["enrollment_id"]

        db.refresh(db_token)
        assert db_token.used_count == 1  # did NOT double-count

        all_devices = db.scalars(
            select(Device).where(Device.gateway_id == seeded["gw_a1"].id)
        ).all()
        assert len(all_devices) == 2  # existing + VES-3DP-002 only

        db_enr = db.get(DeviceEnrollment, reg_body["enrollment_id"])
        assert db_enr.attempt_count == 2

        # 5. Same Idempotency-Key used for a different device identity -> 409 Conflict
        conflict_res = client.post(
            "/api/v1/enrollment/register",
            headers={
                "Authorization": f"Bearer {raw_token}",
                "Idempotency-Key": "ves-3dp-002-init",
            },
            json={**reg_payload, "external_device_id": "VES-3DP-999"},
        )
        assert conflict_res.status_code == 409

        # 6. Exhausted single-use token rejected for a NEW device identity -> 403
        exhausted_res = client.post(
            "/api/v1/enrollment/register",
            headers={"Authorization": f"Bearer {raw_token}"},
            json={**reg_payload, "external_device_id": "VES-3DP-003"},
        )
        assert exhausted_res.status_code == 403

        # 7. Admin can list enrollments
        enr_list = client.get("/api/v1/enrollment/enrollments")
        assert enr_list.status_code == 200
        assert len(enr_list.json()) == 1

        # 8. Audit logs contain zero plaintext secrets
        logs = db.scalars(select(AuditLog)).all()
        actions = {log.action for log in logs}
        assert "ENROLLMENT_TOKEN_CREATED" in actions
        assert "DEVICE_ENROLLED" in actions
        assert "DEVICE_ENROLLMENT_REPLAY" in actions
        assert "DEVICE_ENROLLMENT_DENIED" in actions
        serialized_logs = json.dumps([log.details for log in logs])
        assert raw_token not in serialized_logs
        assert raw_secret not in serialized_logs
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_expired_revoked_malformed_and_transport_policy():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    seeded = _seed_hierarchy(db)
    app.dependency_overrides[get_db] = lambda: db
    _set_admin(seeded["admin_a"].id, Role.ORG_ADMIN.value, org_id=seeded["org_a"].id)
    client = TestClient(app)

    try:
        # Token creation with past expiry rejected
        past_res = client.post(
            "/api/v1/enrollment/tokens",
            json={
                "project_id": seeded["prj_a1"].id,
                "gateway_id": seeded["gw_a1"].id,
                "expires_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            },
        )
        assert past_res.status_code == 400

        # Create valid token, then force-expire it in DB
        exp_tok = client.post(
            "/api/v1/enrollment/tokens",
            json={
                "project_id": seeded["prj_a1"].id,
                "gateway_id": seeded["gw_a1"].id,
                "name": "Expiring Token",
                "max_uses": 5,
            },
        ).json()
        db_exp = db.get(DeviceEnrollmentToken, exp_tok["id"])
        db_exp.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()

        payload = {
            "external_device_id": "VES-3DP-EXP",
            "device_name": "Expired Attempt",
            "connectivity_protocol": "MQTT",
        }
        assert client.post(
            "/api/v1/enrollment/register",
            headers={"Authorization": f"Bearer {exp_tok['enrollment_token']}"},
            json=payload,
        ).status_code == 401

        # Create valid token, then revoke via DELETE endpoint
        rev_tok = client.post(
            "/api/v1/enrollment/tokens",
            json={
                "project_id": seeded["prj_a1"].id,
                "gateway_id": seeded["gw_a1"].id,
                "name": "Revoked Token",
                "max_uses": 5,
            },
        ).json()
        del_res = client.delete(f"/api/v1/enrollment/tokens/{rev_tok['id']}")
        assert del_res.status_code == 204
        assert client.post(
            "/api/v1/enrollment/register",
            headers={"Authorization": f"Bearer {rev_tok['enrollment_token']}"},
            json=payload,
        ).status_code == 401

        # Verify GET with include_revoked=false filters out revoked token
        active_only = client.get("/api/v1/enrollment/tokens?include_revoked=false").json()
        assert all(t["id"] != rev_tok["id"] for t in active_only)

        # Malformed / missing Authorization header rejected
        assert client.post("/api/v1/enrollment/register", json=payload).status_code == 401
        assert client.post(
            "/api/v1/enrollment/register",
            headers={"Authorization": "Bearer not-a-valid-token"},
            json=payload,
        ).status_code == 401

        # Token in URL query param rejected with 400
        assert client.post(
            f"/api/v1/enrollment/register?token={rev_tok['enrollment_token']}",
            headers={"Authorization": f"Bearer {rev_tok['enrollment_token']}"},
            json=payload,
        ).status_code == 400

        # Token in request body rejected with 422 (extra="forbid")
        assert client.post(
            "/api/v1/enrollment/register",
            headers={"Authorization": f"Bearer {rev_tok['enrollment_token']}"},
            json={**payload, "enrollment_token": "should-be-rejected"},
        ).status_code == 422
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_tenant_gateway_scope_isolation_and_rbac():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    seeded = _seed_hierarchy(db)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    try:
        # Operator and Viewer cannot issue enrollment tokens
        _set_admin("op-1", Role.OPERATOR.value, org_id=seeded["org_a"].id, tenant_id=seeded["ten_a"].id)
        assert client.post(
            "/api/v1/enrollment/tokens",
            json={"project_id": seeded["prj_a1"].id, "gateway_id": seeded["gw_a1"].id},
        ).status_code == 403
        assert client.get("/api/v1/enrollment/tokens").status_code == 403

        # Org Admin A cannot create token for Org B project/gateway
        _set_admin(seeded["admin_a"].id, Role.ORG_ADMIN.value, org_id=seeded["org_a"].id)
        assert client.post(
            "/api/v1/enrollment/tokens",
            json={"project_id": seeded["prj_b"].id, "gateway_id": seeded["gw_b"].id},
        ).status_code == 404

        # Org Admin A cannot mismatch project A1 with gateway A2 (belongs to project A2)
        assert client.post(
            "/api/v1/enrollment/tokens",
            json={"project_id": seeded["prj_a1"].id, "gateway_id": seeded["gw_a2"].id},
        ).status_code == 400

        # Create valid token scoped to prj_a1 / gw_a1
        tok_a = client.post(
            "/api/v1/enrollment/tokens",
            json={
                "project_id": seeded["prj_a1"].id,
                "gateway_id": seeded["gw_a1"].id,
                "max_uses": 5,
            },
        ).json()

        # Device cannot enroll outside its authorized tenant, project, or gateway
        for bad_scope in [
            {"tenant_id": seeded["ten_b"].id},
            {"project_id": seeded["prj_a2"].id},
            {"gateway_id": seeded["gw_a2"].id},
        ]:
            res = client.post(
                "/api/v1/enrollment/register",
                headers={"Authorization": f"Bearer {tok_a['enrollment_token']}"},
                json={
                    "external_device_id": "VES-3DP-SCOPE",
                    "device_name": "Scope Escape Attempt",
                    "connectivity_protocol": "MQTT",
                    **bad_scope,
                },
            )
            assert res.status_code == 403

        # Long external_device_id (>20 chars) cleanly derives <=20-char device_code
        long_id = "VES-3DP-FACTORY-LINE-02-ALPHA-999"
        long_res = client.post(
            "/api/v1/enrollment/register",
            headers={"Authorization": f"Bearer {tok_a['enrollment_token']}"},
            json={
                "external_device_id": long_id,
                "device_name": "Long Identity Printer",
                "connectivity_protocol": "MQTT",
                "capabilities": ["telemetry", "heartbeat"],
            },
        )
        assert long_res.status_code == 201, long_res.text
        long_body = long_res.json()
        assert long_body["external_device_id"] == long_id
        assert 2 <= len(long_body["device_code"]) <= 20
        assert long_body["capabilities"] == ["TELEMETRY", "HEARTBEAT"]

        # Org Admin B cannot see or revoke Org Admin A's token or enrollments
        _set_admin("admin-b", Role.ORG_ADMIN.value, org_id=seeded["org_b"].id)
        assert client.get("/api/v1/enrollment/tokens").json() == []
        assert client.get("/api/v1/enrollment/enrollments").json() == []
        assert client.delete(f"/api/v1/enrollment/tokens/{tok_a['id']}").status_code == 404

        # Hard-delete Org A cascades cleanly without FK errors
        prj_a1_id = seeded["prj_a1"].id
        delete_organizations_by_ids(db, [seeded["org_a"].id])
        db.commit()
        assert db.scalars(
            select(DeviceEnrollmentToken).where(DeviceEnrollmentToken.project_id == prj_a1_id)
        ).all() == []
        assert db.scalars(
            select(DeviceEnrollment).where(DeviceEnrollment.project_id == prj_a1_id)
        ).all() == []
    finally:
        app.dependency_overrides.clear()
        db.close()
