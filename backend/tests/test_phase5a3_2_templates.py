"""
Phase 5A.3.2-B — Reusable Device Template Database Architecture tests.

Validates all SQLAlchemy models, relational constraints, generated-column invariants,
enrollment composite foreign keys, hard-delete cleanup, Alembic migration
preflight/upgrade/downgrade, and MySQL 8.4 DDL compilation in isolated databases.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import importlib.util

import pytest
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.dialects import mysql
from sqlalchemy.dialects.mysql import CHAR as MYSQL_CHAR
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import configure_mappers, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateTable

from app.database.base import Base
import app.database.models  # noqa: F401 - register all models
from app.modules.device_provisioning.models.device_enrollment import (
    DeviceEnrollment,
    DeviceEnrollmentToken,
)
from app.modules.device_templates.models import (
    DeviceTemplate,
    DeviceTemplateAssignment,
    DeviceTemplateSensor,
    DeviceTemplateVersion,
)
from app.modules.devices.models.device import Device
from app.modules.gateways.models.gateway import Gateway
from app.modules.organizations.models.organization import Organization
from app.modules.projects.models.project import Project
from app.modules.sensors.schemas.sensor import ModbusRegisterMapping
from app.modules.tenants.models.tenant import Tenant
from app.modules.users.models.user import User
from app.shared.services.hard_delete import delete_projects_by_ids, delete_users_by_ids


@compiles(MYSQL_CHAR, "sqlite")
def _compile_mysql_char_sqlite(element, compiler, **kw):
    return f"CHAR({element.length})"


def _make_engine_and_session_factory():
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
    return engine, sessionmaker(bind=engine, autocommit=False, autoflush=False)


def _seed_hierarchy(db):
    org = Organization(code="ORG_TPL", name="Template Org", email="org@tpl.local", status="ACTIVE")
    db.add(org)
    db.flush()

    tenant = Tenant(
        organization_id=org.id,
        code="TEN_TPL",
        name="Template Tenant",
        email="ten@tpl.local",
        status="ACTIVE",
    )
    db.add(tenant)
    db.flush()

    prj1 = Project(tenant_id=tenant.id, code="PRJ_TPL_1", name="Project 1", status="ACTIVE")
    prj2 = Project(tenant_id=tenant.id, code="PRJ_TPL_2", name="Project 2", status="ACTIVE")
    db.add_all([prj1, prj2])
    db.flush()

    gw1 = Gateway(project_id=prj1.id, code="GW-TPL-1", name="Gateway 1", protocol="MQTT", status="ACTIVE")
    gw2 = Gateway(project_id=prj2.id, code="GW-TPL-2", name="Gateway 2", protocol="MQTT", status="ACTIVE")
    db.add_all([gw1, gw2])
    db.flush()

    user = User(
        organization_id=org.id,
        tenant_id=tenant.id,
        first_name="Tpl",
        last_name="Admin",
        email="admin@tpl.local",
        password_hash="hashed",
        role="Org Admin",
        status="ACTIVE",
        is_active=True,
    )
    db.add(user)
    db.flush()

    dev1 = Device(
        gateway_id=gw1.id,
        code="VES-3DP-002",
        external_device_id="VES-3DP-002",
        enrollment_status="PENDING",
        name="Virtual 3D Printer 02",
        device_category="VIRTUAL",
        management_method="VES_MANAGED",
        connectivity_protocol="MODBUS_TCP",
        status="INACTIVE",
    )
    dev2 = Device(
        gateway_id=gw1.id,
        code="VES-3DP-003",
        external_device_id="VES-3DP-003",
        enrollment_status="ACTIVE",
        name="Virtual 3D Printer 03",
        device_category="INDUSTRIAL",
        management_method="GATEWAY_MANAGED",
        connectivity_protocol="MODBUS_TCP",
        gateway_transport_protocol="MQTT",
        status="ACTIVE",
    )
    db.add_all([dev1, dev2])
    db.commit()

    return {
        "org": org,
        "tenant": tenant,
        "prj1": prj1,
        "prj2": prj2,
        "gw1": gw1,
        "gw2": gw2,
        "user": user,
        "dev1": dev1,
        "dev2": dev2,
    }


def _create_template(db, project_id: str, code: str = "IND-3DP-STD", created_by: str | None = None):
    tpl = DeviceTemplate(
        project_id=project_id,
        code=code,
        name=f"Template {code}",
        device_category="INDUSTRIAL",
        manufacturer="Generic Additive",
        model="ProPrint-X1",
        status="ACTIVE",
        created_by=created_by,
    )
    db.add(tpl)
    db.flush()
    return tpl


def _create_version(
    db,
    template_id: str,
    version_number: int = 1,
    version_label: str = "1.0.0",
    status: str = "DRAFT",
    published_by: str | None = None,
):
    ver = DeviceTemplateVersion(
        template_id=template_id,
        version_number=version_number,
        version_label=version_label,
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
        capabilities_json=json.dumps(["TELEMETRY", "HEARTBEAT"]),
        metadata_schema_json=json.dumps({"type": "object", "properties": {}}),
        status=status,
        published_at=datetime.now(timezone.utc) if status == "PUBLISHED" else None,
        published_by=published_by if status == "PUBLISHED" else None,
    )
    db.add(ver)
    db.flush()
    return ver


def test_template_creation_and_project_scoped_uniqueness():
    _, SessionLocal = _make_engine_and_session_factory()
    db = SessionLocal()
    try:
        ctx = _seed_hierarchy(db)

        tpl1 = _create_template(db, ctx["prj1"].id, code="IND-3DP-STD", created_by=ctx["user"].id)
        # Same code allowed in a different project.
        tpl2 = _create_template(db, ctx["prj2"].id, code="IND-3DP-STD", created_by=ctx["user"].id)
        db.commit()
        assert tpl1.id != tpl2.id
        assert tpl1.project_id == ctx["prj1"].id
        assert tpl2.project_id == ctx["prj2"].id

        # Duplicate code in the same project MUST fail.
        dup = DeviceTemplate(
            project_id=ctx["prj1"].id,
            code="IND-3DP-STD",
            name="Duplicate Template",
            device_category="INDUSTRIAL",
        )
        db.add(dup)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_multiple_versions_and_duplicate_version_rejection():
    _, SessionLocal = _make_engine_and_session_factory()
    db = SessionLocal()
    try:
        ctx = _seed_hierarchy(db)
        tpl = _create_template(db, ctx["prj1"].id)
        v1 = _create_version(db, tpl.id, 1, "1.0.0", status="PUBLISHED", published_by=ctx["user"].id)
        v2 = _create_version(db, tpl.id, 2, "1.1.0", status="DRAFT")
        db.commit()

        assert len(tpl.versions) == 2
        assert v1.protocol_config["port"] == 502
        assert v2.capabilities == ["TELEMETRY", "HEARTBEAT"]

        # Duplicate version_number
        db.add(
            DeviceTemplateVersion(
                template_id=tpl.id,
                version_number=1,
                version_label="1.0.1",
                connectivity_protocol="MODBUS_TCP",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Duplicate version_label
        db.add(
            DeviceTemplateVersion(
                template_id=tpl.id,
                version_number=3,
                version_label="1.0.0",
                connectivity_protocol="MODBUS_TCP",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Invalid version_number (< 1)
        db.add(
            DeviceTemplateVersion(
                template_id=tpl.id,
                version_number=0,
                version_label="0.0.0",
                connectivity_protocol="MODBUS_TCP",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_sensor_definitions_uniqueness_ranges_and_register_mapping():
    _, SessionLocal = _make_engine_and_session_factory()
    db = SessionLocal()
    try:
        ctx = _seed_hierarchy(db)
        tpl = _create_template(db, ctx["prj1"].id)
        v1 = _create_version(db, tpl.id, 1, "1.0.0")
        v2 = _create_version(db, tpl.id, 2, "2.0.0")

        mapping = ModbusRegisterMapping(
            protocol="MODBUS_TCP",
            unit_id=1,
            function_code=3,
            register_address=2,
            register_offset=0,
            register_count=2,
            data_type="float32",
            word_order="big",
            byte_order="big",
            scale=1.0,
            offset=0.0,
            polling_interval_sec=5,
        )

        s1 = DeviceTemplateSensor(
            template_version_id=v1.id,
            code="POWER",
            name="Power Consumption",
            sensor_type="POWER",
            unit="W",
            data_type="number",
            min_value=0.0,
            max_value=5000.0,
            sampling_interval=5,
            calibration_scale=1.0,
            calibration_offset=0.0,
            register_mapping_json=mapping.model_dump_json(),
            is_required=True,
            display_order=1,
        )
        # Same sensor code allowed in a different version.
        s2 = DeviceTemplateSensor(
            template_version_id=v2.id,
            code="POWER",
            name="Power Consumption v2",
            sensor_type="POWER",
            unit="W",
            data_type="number",
        )
        db.add_all([s1, s2])
        db.commit()

        assert s1.register_mapping is not None
        assert s1.register_mapping["register_address"] == 2
        assert s1.register_mapping["data_type"] == "float32"
        assert s1.register_mapping["register_count"] == 2

        # Duplicate sensor code within the same version MUST fail.
        db.add(
            DeviceTemplateSensor(
                template_version_id=v1.id,
                code="POWER",
                name="Duplicate Power",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # min_value > max_value MUST fail.
        db.add(
            DeviceTemplateSensor(
                template_version_id=v1.id,
                code="BAD_RANGE",
                name="Bad Range",
                min_value=100.0,
                max_value=50.0,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # sampling_interval < 1 MUST fail.
        db.add(
            DeviceTemplateSensor(
                template_version_id=v1.id,
                code="BAD_INT",
                name="Bad Interval",
                sampling_interval=0,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # calibration_scale == 0 MUST fail.
        db.add(
            DeviceTemplateSensor(
                template_version_id=v1.id,
                code="BAD_SCALE",
                name="Bad Scale",
                calibration_scale=0.0,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # display_order < 0 MUST fail.
        db.add(
            DeviceTemplateSensor(
                template_version_id=v1.id,
                code="BAD_ORD",
                name="Bad Order",
                display_order=-1,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_assignments_single_active_invariant_and_multiple_history():
    _, SessionLocal = _make_engine_and_session_factory()
    db = SessionLocal()
    try:
        ctx = _seed_hierarchy(db)
        tpl = _create_template(db, ctx["prj1"].id)
        v1 = _create_version(db, tpl.id, 1, "1.0.0", status="PUBLISHED", published_by=ctx["user"].id)
        v2 = _create_version(db, tpl.id, 2, "2.0.0", status="PUBLISHED", published_by=ctx["user"].id)
        now = datetime.now(timezone.utc)

        # Multiple historical rows with the SAME status MUST be allowed.
        h1 = DeviceTemplateAssignment(
            device_id=ctx["dev2"].id,
            template_version_id=v1.id,
            assigned_by=ctx["user"].id,
            assigned_at=now - timedelta(days=3),
            ended_at=now - timedelta(days=2),
            assignment_source="ENROLLMENT",
            status="SUPERSEDED",
        )
        h2 = DeviceTemplateAssignment(
            device_id=ctx["dev2"].id,
            template_version_id=v2.id,
            assigned_by=ctx["user"].id,
            assigned_at=now - timedelta(days=2),
            ended_at=now - timedelta(days=1),
            assignment_source="UPGRADE",
            status="SUPERSEDED",
        )
        h3 = DeviceTemplateAssignment(
            device_id=ctx["dev2"].id,
            template_version_id=v1.id,
            assigned_by=ctx["user"].id,
            assigned_at=now - timedelta(days=1),
            ended_at=now - timedelta(hours=1),
            assignment_source="ROLLBACK",
            status="REMOVED",
        )
        active = DeviceTemplateAssignment(
            device_id=ctx["dev2"].id,
            template_version_id=v2.id,
            assigned_by=ctx["user"].id,
            assigned_at=now,
            assignment_source="MANUAL",
            status="ACTIVE",
        )
        db.add_all([h1, h2, h3, active])
        db.commit()

        assert h1.active_device_id is None
        assert h2.active_device_id is None
        assert h3.active_device_id is None
        assert active.active_device_id == ctx["dev2"].id

        # Second ACTIVE assignment for the same device MUST fail.
        db.add(
            DeviceTemplateAssignment(
                device_id=ctx["dev2"].id,
                template_version_id=v1.id,
                assignment_source="UPGRADE",
                status="ACTIVE",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Existing PENDING device VES-3DP-002 remains unassigned and intact.
        dev1_reloaded = db.get(Device, ctx["dev1"].id)
        assert dev1_reloaded is not None
        assert dev1_reloaded.code == "VES-3DP-002"
        assert dev1_reloaded.enrollment_status == "PENDING"
        dev1_assignments = db.scalars(
            select(DeviceTemplateAssignment).where(DeviceTemplateAssignment.device_id == dev1_reloaded.id)
        ).all()
        assert dev1_assignments == []

        # ACTIVE assignment with non-NULL ended_at MUST fail.
        db.add(
            DeviceTemplateAssignment(
                device_id=ctx["dev1"].id,
                template_version_id=v1.id,
                assignment_source="MANUAL",
                status="ACTIVE",
                ended_at=now,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_enrollment_template_version_consistency_and_cross_project_isolation():
    _, SessionLocal = _make_engine_and_session_factory()
    db = SessionLocal()
    try:
        ctx = _seed_hierarchy(db)
        tpl1 = _create_template(db, ctx["prj1"].id, code="TPL-P1-A")
        tpl1_b = _create_template(db, ctx["prj1"].id, code="TPL-P1-B")
        tpl2 = _create_template(db, ctx["prj2"].id, code="TPL-P2-A")
        v1 = _create_version(db, tpl1.id, 1, "1.0.0", status="PUBLISHED")
        v1_b = _create_version(db, tpl1_b.id, 1, "1.0.0", status="PUBLISHED")
        expires = datetime.now(timezone.utc) + timedelta(hours=24)

        # 1. Template-less token and enrollment remain valid.
        tok_none = DeviceEnrollmentToken(
            token_id="tok_none",
            token_hash="h" * 64,
            project_id=ctx["prj1"].id,
            gateway_id=ctx["gw1"].id,
            template_id=None,
            template_version_id=None,
            expires_at=expires,
        )
        enr_none = DeviceEnrollment(
            project_id=ctx["prj1"].id,
            gateway_id=ctx["gw1"].id,
            device_id=ctx["dev1"].id,
            external_device_id="VES-3DP-002",
            device_name="Virtual 3D Printer 02",
            template_id=None,
            template_version_id=None,
            status="PENDING",
        )
        # 2. Valid same-project template without pinned version.
        tok_tpl = DeviceEnrollmentToken(
            token_id="tok_tpl",
            token_hash="a" * 64,
            project_id=ctx["prj1"].id,
            gateway_id=ctx["gw1"].id,
            template_id=tpl1.id,
            template_version_id=None,
            expires_at=expires,
        )
        # 3. Valid same-project template with matching pinned version.
        tok_pin = DeviceEnrollmentToken(
            token_id="tok_pin",
            token_hash="b" * 64,
            project_id=ctx["prj1"].id,
            gateway_id=ctx["gw1"].id,
            template_id=tpl1.id,
            template_version_id=v1.id,
            expires_at=expires,
        )
        enr_pin = DeviceEnrollment(
            enrollment_token_id=None,
            project_id=ctx["prj1"].id,
            gateway_id=ctx["gw1"].id,
            device_id=ctx["dev2"].id,
            external_device_id="VES-3DP-003",
            device_name="Virtual 3D Printer 03",
            template_id=tpl1.id,
            template_version_id=v1.id,
            status="ACTIVE",
        )
        db.add_all([tok_none, enr_none, tok_tpl, tok_pin, enr_pin])
        db.commit()

        assert tok_pin.template is not None and tok_pin.template.id == tpl1.id
        assert tok_pin.template_version is not None and tok_pin.template_version.id == v1.id
        assert enr_pin.template_version is not None and enr_pin.template_version.id == v1.id

        # 4. Cross-project template_id MUST be rejected by composite FK.
        db.add(
            DeviceEnrollmentToken(
                token_id="tok_cross",
                token_hash="c" * 64,
                project_id=ctx["prj1"].id,
                gateway_id=ctx["gw1"].id,
                template_id=tpl2.id,
                expires_at=expires,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # 5. Version belonging to a different template MUST be rejected.
        db.add(
            DeviceEnrollmentToken(
                token_id="tok_mismatch",
                token_hash="d" * 64,
                project_id=ctx["prj1"].id,
                gateway_id=ctx["gw1"].id,
                template_id=tpl1.id,
                template_version_id=v1_b.id,
                expires_at=expires,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # 6. template_version_id without template_id MUST be rejected.
        db.add(
            DeviceEnrollment(
                project_id=ctx["prj1"].id,
                gateway_id=ctx["gw1"].id,
                external_device_id="VES-3DP-NO-TPL",
                device_name="Missing Template ID",
                template_id=None,
                template_version_id=v1.id,
                status="PENDING",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # 7. Deleting a template referenced by enrollment history MUST be blocked.
        db.delete(tpl1)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_project_hard_delete_and_user_nullify_behavior():
    _, SessionLocal = _make_engine_and_session_factory()
    db = SessionLocal()
    try:
        ctx = _seed_hierarchy(db)
        tpl = _create_template(db, ctx["prj1"].id, created_by=ctx["user"].id)
        ver = _create_version(db, tpl.id, 1, "1.0.0", status="PUBLISHED", published_by=ctx["user"].id)
        sensor = DeviceTemplateSensor(
            template_version_id=ver.id,
            code="NOZZLE_TEMP",
            name="Nozzle Temp",
            sensor_type="TEMPERATURE",
            unit="C",
        )
        assignment = DeviceTemplateAssignment(
            device_id=ctx["dev2"].id,
            template_version_id=ver.id,
            assigned_by=ctx["user"].id,
            assignment_source="MANUAL",
            status="ACTIVE",
        )
        tok = DeviceEnrollmentToken(
            token_id="tok_del",
            token_hash="e" * 64,
            project_id=ctx["prj1"].id,
            gateway_id=ctx["gw1"].id,
            template_id=tpl.id,
            template_version_id=ver.id,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=12),
            created_by=ctx["user"].id,
        )
        enr = DeviceEnrollment(
            enrollment_token_id=None,
            project_id=ctx["prj1"].id,
            gateway_id=ctx["gw1"].id,
            device_id=ctx["dev2"].id,
            external_device_id="VES-3DP-003",
            device_name="Virtual 3D Printer 03",
            template_id=tpl.id,
            template_version_id=ver.id,
            status="ACTIVE",
        )
        db.add_all([sensor, assignment, tok, enr])
        db.commit()

        # Deleting the user nullifies template/version/assignment actor FKs cleanly.
        prj1_id = ctx["prj1"].id
        prj2_id = ctx["prj2"].id
        tpl_id = tpl.id
        ver_id = ver.id
        sensor_id = sensor.id
        assignment_id = assignment.id

        delete_users_by_ids(db, [ctx["user"].id])
        db.commit()
        db.expire_all()
        assert db.get(DeviceTemplate, tpl_id).created_by is None
        assert db.get(DeviceTemplateVersion, ver_id).published_by is None
        assert db.get(DeviceTemplateAssignment, assignment_id).assigned_by is None

        # Deleting the project cleans up devices, assignments, enrollments, tokens,
        # template sensors, versions, templates, and the project itself.
        delete_projects_by_ids(db, [prj1_id])
        db.commit()
        db.expire_all()

        assert db.get(Project, prj1_id) is None
        assert db.get(DeviceTemplate, tpl_id) is None
        assert db.get(DeviceTemplateVersion, ver_id) is None
        assert db.get(DeviceTemplateSensor, sensor_id) is None
        assert db.get(DeviceTemplateAssignment, assignment_id) is None
        # Project 2 remains untouched.
        assert db.get(Project, prj2_id) is not None
    finally:
        db.close()


def _load_migration_module(path: Path):
    spec = importlib.util.spec_from_file_location("mig_5a3_2", str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_alembic_migration_upgrade_downgrade_and_preflight_protection():
    mig_path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "20261226_phase5a3_2_device_templates.py"
    )
    mig = _load_migration_module(mig_path)
    assert mig.revision == "20261226_5a3_2_tpl"
    assert mig.down_revision == "20261224_5a3_1_enr"

    def _build_pre_migration_db():
        engine = create_engine("sqlite:///:memory:")
        with engine.begin() as conn:
            conn.execute(text("PRAGMA foreign_keys=ON"))
            conn.execute(text("CREATE TABLE users (id CHAR(36) PRIMARY KEY)"))
            conn.execute(text("CREATE TABLE projects (id CHAR(36) PRIMARY KEY)"))
            conn.execute(text("CREATE TABLE gateways (id CHAR(36) PRIMARY KEY, project_id CHAR(36) NOT NULL REFERENCES projects(id))"))
            conn.execute(text("CREATE TABLE devices (id CHAR(36) PRIMARY KEY, gateway_id CHAR(36) NOT NULL REFERENCES gateways(id))"))
            conn.execute(
                text(
                    """
                    CREATE TABLE device_enrollment_tokens (
                        id CHAR(36) PRIMARY KEY,
                        token_id VARCHAR(32) NOT NULL UNIQUE,
                        token_hash VARCHAR(64) NOT NULL UNIQUE,
                        name VARCHAR(150) NOT NULL DEFAULT 'Enrollment Token',
                        project_id CHAR(36) NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                        gateway_id CHAR(36) NOT NULL REFERENCES gateways(id) ON DELETE CASCADE,
                        template_id CHAR(36),
                        expires_at DATETIME NOT NULL,
                        max_uses INTEGER NOT NULL DEFAULT 1,
                        used_count INTEGER NOT NULL DEFAULT 0,
                        revoked_at DATETIME,
                        created_by CHAR(36) REFERENCES users(id) ON DELETE SET NULL,
                        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        is_active BOOLEAN NOT NULL DEFAULT 1
                    )
                    """
                )
            )
            conn.execute(text("CREATE INDEX ix_device_enrollment_tokens_template_id ON device_enrollment_tokens (template_id)"))
            conn.execute(
                text(
                    """
                    CREATE TABLE device_enrollments (
                        id CHAR(36) PRIMARY KEY,
                        enrollment_token_id CHAR(36) REFERENCES device_enrollment_tokens(id) ON DELETE SET NULL,
                        project_id CHAR(36) NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                        gateway_id CHAR(36) NOT NULL REFERENCES gateways(id) ON DELETE CASCADE,
                        device_id CHAR(36) REFERENCES devices(id) ON DELETE SET NULL,
                        external_device_id VARCHAR(100) NOT NULL,
                        device_name VARCHAR(150) NOT NULL,
                        model VARCHAR(100),
                        firmware_version VARCHAR(50),
                        connectivity_protocol VARCHAR(30) NOT NULL DEFAULT 'MQTT',
                        capabilities_json TEXT,
                        template_id CHAR(36),
                        idempotency_key VARCHAR(128),
                        status VARCHAR(30) NOT NULL DEFAULT 'PENDING',
                        attempt_count INTEGER NOT NULL DEFAULT 1,
                        last_error TEXT,
                        source_ip VARCHAR(45),
                        last_attempt_at DATETIME,
                        enrolled_at DATETIME,
                        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        is_active BOOLEAN NOT NULL DEFAULT 1
                    )
                    """
                )
            )
            conn.execute(text("INSERT INTO projects (id) VALUES ('prj-1')"))
            conn.execute(text("INSERT INTO gateways (id, project_id) VALUES ('gw-1', 'prj-1')"))
            conn.execute(text("INSERT INTO devices (id, gateway_id) VALUES ('dev-1', 'gw-1')"))
            conn.execute(
                text(
                    """
                    INSERT INTO device_enrollments
                        (id, project_id, gateway_id, device_id, external_device_id, device_name, template_id, status)
                    VALUES
                        ('enr-1', 'prj-1', 'gw-1', 'dev-1', 'VES-3DP-002', 'Virtual 3D Printer 02', NULL, 'PENDING')
                    """
                )
            )
        return engine

    # Part A: Clean upgrade and downgrade preserving existing NULL template rows.
    engine = _build_pre_migration_db()
    with engine.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig.upgrade()

        insp = inspect(conn)
        for tbl in (
            "device_templates",
            "device_template_versions",
            "device_template_sensors",
            "device_template_assignments",
        ):
            assert insp.has_table(tbl)

        row = conn.execute(
            text("SELECT external_device_id, template_id, template_version_id, status FROM device_enrollments WHERE id='enr-1'")
        ).fetchone()
        assert row == ("VES-3DP-002", None, None, "PENDING")

        with Operations.context(ctx):
            mig.downgrade()

        insp_after = inspect(conn)
        assert not insp_after.has_table("device_templates")
        assert not insp_after.has_table("device_template_assignments")
        row_after = conn.execute(
            text("SELECT external_device_id, template_id, status FROM device_enrollments WHERE id='enr-1'")
        ).fetchone()
        assert row_after == ("VES-3DP-002", None, "PENDING")

    # Part B: Preflight validation aborts on orphaned template_id without mutating data.
    bad_engine = _build_pre_migration_db()
    with bad_engine.begin() as conn:
        conn.execute(text("UPDATE device_enrollments SET template_id='orphan-tpl' WHERE id='enr-1'"))
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            with pytest.raises(RuntimeError, match="orphaned or cross-project template_id"):
                mig.upgrade()
        # Incompatible row was NOT silently nullified or deleted.
        tpl_val = conn.execute(text("SELECT template_id FROM device_enrollments WHERE id='enr-1'")).scalar()
        assert tpl_val == "orphan-tpl"


def test_mysql_ddl_compilation_and_mappers():
    configure_mappers()
    dialect = mysql.dialect()

    assignments_ddl = str(CreateTable(DeviceTemplateAssignment.__table__).compile(dialect=dialect))
    assert "GENERATED ALWAYS AS" in assignments_ddl
    assert "STORED" in assignments_ddl
    assert "uq_template_assignment_active_device" in assignments_ddl
    assert "ON DELETE RESTRICT" in assignments_ddl

    templates_ddl = str(CreateTable(DeviceTemplate.__table__).compile(dialect=dialect))
    assert "uq_device_template_project_code" in templates_ddl
    assert "uq_device_template_id_project" in templates_ddl

    versions_ddl = str(CreateTable(DeviceTemplateVersion.__table__).compile(dialect=dialect))
    assert "uq_template_version_template_number" in versions_ddl
    assert "uq_template_version_template_label" in versions_ddl
    assert "uq_template_version_id_template" in versions_ddl

    sensors_ddl = str(CreateTable(DeviceTemplateSensor.__table__).compile(dialect=dialect))
    assert "uq_template_sensor_version_code" in sensors_ddl
    assert "ck_template_sensors_min_max" in sensors_ddl
