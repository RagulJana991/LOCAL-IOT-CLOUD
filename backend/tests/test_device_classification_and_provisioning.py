"""Tests for device classification, typed protocol configs, dynamic provisioning, and command capability enforcement."""

from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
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
from app.modules.commands.schemas.command import CommandCreate
from app.modules.commands.services.command_service import CommandService
from app.modules.device_provisioning.services.provisioning_service import ProvisioningService
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_capability import DeviceCapability
from app.modules.devices.models.device_credential import DeviceCredential
from app.modules.devices.models.device_protocol_config import DeviceProtocolConfig
from app.modules.devices.schemas.device import DeviceCreate
from app.modules.devices.schemas.protocol_config import DeviceProtocolConfigUpsertRequest
from app.modules.devices.services.capability_service import CapabilityService, DeviceCapabilityItem
from app.modules.devices.services.device_service import DeviceService
from app.modules.devices.services.protocol_adapter_registry import (
    get_protocol_adapter_status,
    list_all_protocol_adapters,
)
from app.modules.devices.services.protocol_config_service import ProtocolConfigService
from app.modules.gateways.models.gateway import Gateway
from app.modules.licensing.policy.models import LicenseSnapshot
from app.modules.organizations.models.organization import Organization
from app.modules.projects.models.project import Project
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


def _seed_hierarchy(db, suffix: str = "1"):
    org = Organization(code=f"ORG_{suffix}", name=f"Org {suffix}", email=f"org-{suffix}@test.local", status="ACTIVE")
    db.add(org)
    db.flush()

    tenant = Tenant(
        organization_id=org.id,
        code=f"TEN_{suffix}",
        name=f"Tenant {suffix}",
        email=f"tenant-{suffix}@test.local",
        status="ACTIVE",
    )
    db.add(tenant)
    db.flush()

    project = Project(tenant_id=tenant.id, code=f"PRJ_{suffix}", name=f"Project {suffix}", status="ACTIVE")
    db.add(project)
    db.flush()

    gateway = Gateway(
        project_id=project.id,
        code=f"GW_{suffix}",
        name=f"Gateway {suffix}",
        protocol="MQTT",
        status="ACTIVE",
    )
    db.add(gateway)
    db.flush()
    return org, tenant, project, gateway


def test_legacy_device_classification_defaults_preserved():
    db = _make_session()
    _, _, _, gateway = _seed_hierarchy(db, "legacy")
    svc = DeviceService()
    created = svc.create_device(
        db,
        gateway.id,
        DeviceCreate(code="LEGACY01", name="Legacy Sensor Node", device_type="sensor_node"),
    )

    assert created.device_type == "sensor_node"
    assert created.device_category == "UNCLASSIFIED"
    assert created.management_method == "MANUAL"
    assert created.connectivity_protocol == "MQTT"
    assert created.communication_mode == "PUSH"
    assert created.api_key is not None


def test_protocol_config_validation_secret_rejection_and_adapter_honesty():
    # Plaintext secret must be rejected
    with pytest.raises(ValueError, match="Plaintext secret"):
        DeviceProtocolConfigUpsertRequest(
            protocol="MQTT",
            communication_mode="PUSH",
            config={"broker_host": "localhost", "broker_port": 8883, "password": "secret"},
        )

    # Invalid OPC UA URL rejected
    with pytest.raises(ValueError, match="opc.tcp://"):
        DeviceProtocolConfigUpsertRequest(
            protocol="OPC_UA",
            communication_mode="POLLING",
            config={"endpoint_url": "http://bad-url:4840"},
        )

    # Adapter readiness distinguishes operational vs config-only / unsupported
    mqtt_status = get_protocol_adapter_status("MQTT")
    assert mqtt_status.runtime_operational is True
    assert mqtt_status.status == "OPERATIONAL"

    modbus_tcp = get_protocol_adapter_status("MODBUS_TCP")
    assert modbus_tcp.schema_supported is True
    assert modbus_tcp.runtime_operational is False
    assert modbus_tcp.status == "CONFIG_ONLY"

    opc_ua = get_protocol_adapter_status("OPC_UA")
    assert opc_ua.schema_supported is True
    assert opc_ua.runtime_operational is False
    assert opc_ua.status == "NOT_SUPPORTED"

    all_adapters = list_all_protocol_adapters()
    assert len(all_adapters) == 8


def test_ves_virtual_provisioning_without_ssh_and_capability_enforcement():
    db = _make_session()
    _, _, _, gateway = _seed_hierarchy(db, "ves")

    device = Device(
        gateway_id=gateway.id,
        code="VES-3DP-TEST",
        name="Virtual 3D Printer",
        device_type="sensor_node",
        device_category="VIRTUAL",
        management_method="VES_MANAGED",
        connectivity_protocol="MQTT",
        communication_mode="PUSH",
        status="ACTIVE",
    )
    db.add(device)
    db.flush()

    cred = DeviceCredential(
        device_id=device.id,
        key_id="KEYID12345",
        secret_hash="hashed_secret_never_exposed",
        name="Primary MQTT Key",
        is_active=True,
    )
    db.add(cred)
    db.add(Sensor(device_id=device.id, code="NOZZLE_TEMP", name="Nozzle Temp", sensor_type="TEMPERATURE", unit="C", is_active=True))
    db.add(Sensor(device_id=device.id, code="BED_TEMP", name="Bed Temp", sensor_type="TEMPERATURE", unit="C", is_active=True))
    db.commit()

    # Run dynamic provisioning via ProvisioningService — no SSH connection record required
    job = ProvisioningService(db).start_provisioning(device.id)
    assert job.status == "SUCCESS"
    assert job.job_type == "VES_VIRTUAL_PROVISION"
    assert job.current_step == "VES_SIMULATION_READY"

    proto_cfg = ProtocolConfigService.get_protocol_config(db, device.id)
    assert proto_cfg.protocol == "MQTT"
    assert proto_cfg.credential_ref == "KEYID12345"
    assert "hashed_secret" not in str(proto_cfg.config)

    # Capabilities declared by VES provisioner
    caps = CapabilityService.get_capabilities(db, device.id)
    keys = {c.capability_key for c in caps.capabilities if c.supported}
    assert {"START_SIMULATION", "PAUSE_SIMULATION", "INJECT_FAULT"}.issubset(keys)
    assert "RELAY_SET" not in keys

    # Command enforcement: allow supported VES command, block unsupported RELAY_SET / RESTART
    with (
        patch("app.modules.commands.services.command_service.license_policy.get_snapshot", return_value=SimpleNamespace()),
        patch("app.modules.commands.services.command_service.license_policy.ensure_operation"),
        patch("app.modules.commands.services.command_service.license_policy.ensure_feature"),
    ):
        cmd = CommandService.enqueue_command(
            db,
            device.id,
            CommandCreate(command_type="START_SIMULATION", payload={}),
        )
        assert cmd.command_type == "START_SIMULATION"
        assert cmd.status == "QUEUED"

        with pytest.raises(Exception) as exc_info:
            CommandService.enqueue_command(
                db,
                device.id,
                CommandCreate(command_type="RELAY_SET", payload={"relay": 1, "state": "ON"}),
            )
        assert "not supported" in str(exc_info.value)


def test_ssh_managed_compatibility_and_sensor_only_rejection():
    db = _make_session()
    _, _, _, gateway = _seed_hierarchy(db, "ssh")

    linux_dev = Device(
        gateway_id=gateway.id,
        code="RPI-EDGE-01",
        name="Linux Edge Node",
        device_category="LINUX",
        management_method="SSH_MANAGED",
        connectivity_protocol="MQTT",
        communication_mode="PUSH",
        status="ACTIVE",
    )
    embedded_dev = Device(
        gateway_id=gateway.id,
        code="ESP32-TEMP-01",
        name="ESP32 Sensor",
        device_category="EMBEDDED",
        management_method="EXTERNALLY_MANAGED",
        connectivity_protocol="MQTT",
        communication_mode="PUSH",
        status="ACTIVE",
    )
    db.add_all([linux_dev, embedded_dev])
    db.commit()

    # Linux/SSH device preserves SSH provisioning workflow (fails step 1 without SSH connection config -> FAILED job)
    ssh_job = ProvisioningService(db).start_provisioning(linux_dev.id)
    assert ssh_job.job_type == "FULL_PROVISION"
    assert ssh_job.status == "FAILED"
    assert ssh_job.current_step == "CONNECTION_TEST"

    # Embedded externally-managed device rejects SSH provisioning upfront (HTTP 400)
    with pytest.raises(Exception) as emb_exc:
        ProvisioningService(db).start_provisioning(embedded_dev.id)
    assert "EXTERNALLY_MANAGED" in str(emb_exc.value)

    # Router endpoints test with TenantGuard override
    client = TestClient(app)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id="u1", role="SUPERADMIN", is_active=True
    )
    app.dependency_overrides[get_access_scope] = lambda: AccessScope(
        is_global=True, organization_id=None, tenant_id=None, role="SUPERADMIN"
    )
    try:
        res_adapters = client.get("/api/v1/devices/protocol-adapters")
        assert res_adapters.status_code == 200
        protos = {row["protocol"]: row for row in res_adapters.json()}
        assert protos["MQTT"]["runtime_operational"] is True
        assert protos["MODBUS_RTU"]["runtime_operational"] is False

        res_caps = client.put(
            f"/api/v1/devices/{embedded_dev.id}/capabilities",
            json={
                "capabilities": [
                    {
                        "capability_key": "SET_INTERVAL",
                        "display_name": "Set Interval",
                        "category": "config",
                        "supported": True,
                        "source": "manual",
                    }
                ]
            },
        )
        assert res_caps.status_code == 200
        assert res_caps.json()["capabilities"][0]["capability_key"] == "SET_INTERVAL"
    finally:
        app.dependency_overrides.clear()
