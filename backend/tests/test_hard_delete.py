"""
Tests for cascading hard-delete behavior across the IoT resource hierarchy.
Uses an in-memory SQLite database with PRAGMA foreign_keys=ON to strictly
enforce all relational foreign-key constraints.
"""

from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects.mysql import CHAR as MYSQL_CHAR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.database.base import Base
import app.shared.services.hard_delete  # noqa: F401 - ensures all models are registered
from app.modules.administration.models.audit_log import AuditLog
from app.modules.alerts.models.alert import Alert
from app.modules.auth.models.api_key import ApiKey
from app.modules.auth.models.user_session import UserSession
from app.modules.channels.models.channel import (
    Channel,
    ChannelApiKey,
    ChannelField,
    ChannelVisibility,
    ChannelWebhook,
    ApiKeyType,
    WebhookDeliveryLog,
)
from app.modules.commands.models.command import DeviceCommand
from app.modules.dashboards.models.dashboard import Dashboard
from app.modules.dashboards.services.dashboard_service import DashboardService
from app.modules.dashboards.repositories.dashboard_repository import DashboardRepository
from app.modules.device_provisioning.models.device_agent import DeviceAgent
from app.modules.device_provisioning.models.device_connection import DeviceConnection
from app.modules.device_provisioning.models.hardware_component import HardwareComponent
from app.modules.device_provisioning.models.provisioning_job import ProvisioningJob
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_credential import DeviceCredential
from app.modules.devices.schemas.device import DeviceFilter
from app.modules.devices.services.device_service import DeviceService
from app.modules.gateways.models.gateway import Gateway
from app.modules.gateways.services.gateway_service import GatewayService
from app.modules.organizations.models.organization import Organization
from app.modules.organizations.services.organization_service import OrganizationService
from app.modules.ota.models.deployment import Deployment
from app.modules.ota.models.deployment_device import DeploymentDevice
from app.modules.ota.models.firmware import Firmware
from app.modules.projects.models.project import Project
from app.modules.projects.services.project_service import ProjectService
from app.modules.rules.models.rule import Rule
from app.modules.rules.repositories.rule_repository import RuleRepository
from app.modules.rules.services.rule_service import RuleService
from app.modules.sensors.models.sensor import Sensor
from app.modules.sensors.services.sensor_service import SensorService
from app.modules.tenants.models.tenant import Tenant
from app.modules.tenants.schemas.tenant import TenantFilter
from app.modules.tenants.services.tenant_service import TenantService
from app.modules.users.models.user import User
from app.modules.widgets.models.widget import Widget
from app.modules.widgets.repositories.widget_repository import WidgetRepository
from app.modules.widgets.services.widget_service import WidgetService
from datetime import datetime, timezone


@compiles(MYSQL_CHAR, "sqlite")
def _compile_mysql_char_sqlite(element, compiler, **kw):
    return f"CHAR({element.length})"


def _make_session():
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    return SessionLocal()


def _seed_full_hierarchy(db):
    org = Organization(code="ORG1", name="Org One", email="org1@example.com")
    db.add(org)
    db.flush()

    tenant = Tenant(
        organization_id=org.id,
        code="TEN1",
        name="Tenant One",
        email="ten1@example.com",
    )
    db.add(tenant)
    db.flush()

    user = User(
        organization_id=org.id,
        tenant_id=tenant.id,
        first_name="Jane",
        last_name="Doe",
        email="jane@example.com",
        password_hash="hash",
        role="Org Admin",
    )
    db.add(user)
    db.flush()

    audit = AuditLog(user_id=user.id, action="LOGIN")
    session = UserSession(
        user_id=user.id,
        token_id="tok1",
        refresh_token_hash="rhash",
        expires_at=datetime.now(timezone.utc),
    )
    api_key = ApiKey(
        organization_id=org.id,
        tenant_id=tenant.id,
        name="Key 1",
        key_hash="khash",
        prefix="pk_1",
    )
    db.add_all([audit, session, api_key])

    project = Project(tenant_id=tenant.id, code="PRJ1", name="Project One")
    db.add(project)
    db.flush()

    gateway = Gateway(project_id=project.id, code="GW1", name="Gateway One")
    db.add(gateway)
    db.flush()

    device = Device(gateway_id=gateway.id, code="DEV1", name="Device One")
    db.add(device)
    db.flush()

    sensor = Sensor(device_id=device.id, code="TEMP1", name="Temp Sensor")
    db.add(sensor)
    db.flush()

    rule = Rule(
        project_id=project.id,
        sensor_id=sensor.id,
        code="RULE1",
        name="High Temp",
        condition=">",
        threshold=50.0,
        action_type="CREATE_ALERT",
        action_config={},
    )
    db.add(rule)
    db.flush()

    alert = Alert(
        rule_id=rule.id,
        sensor_id=sensor.id,
        device_id=device.id,
        title="Overheat",
        message="Too hot",
    )
    cred = DeviceCredential(device_id=device.id, key_id="kid1", secret_hash="shash")
    conn = DeviceConnection(
        device_id=device.id, host="127.0.0.1", username="pi"
    )
    cmd = DeviceCommand(device_id=device.id, command_type="REBOOT")
    agent = DeviceAgent(device_id=device.id)
    hw = HardwareComponent(device_id=device.id, component_type="I2C", name="BME280")
    job = ProvisioningJob(device_id=device.id, job_type="INSTALL_AGENT")
    db.add_all([alert, cred, conn, cmd, agent, hw, job])

    dashboard = Dashboard(project_id=project.id, code="DASH1", name="Main Dash")
    db.add(dashboard)
    db.flush()
    widget = Widget(
        dashboard_id=dashboard.id,
        code="W1",
        name="Temp Chart",
        widget_type="line",
        query_config={},
    )
    db.add(widget)

    channel = Channel(
        name="Chan 1",
        project_id=project.id,
        visibility=ChannelVisibility.PRIVATE,
        owner_id=user.id,
    )
    db.add(channel)
    db.flush()
    ch_field = ChannelField(channel_id=channel.id, field_key="field1", name="Temp")
    ch_key = ChannelApiKey(
        channel_id=channel.id,
        key_id="ck1",
        key_hash="chash",
        key_type=ApiKeyType.READ,
    )
    webhook = ChannelWebhook(
        channel_id=channel.id,
        name="WH1",
        target_url="https://example.com",
        trigger_events=["data"],
    )
    db.add_all([ch_field, ch_key, webhook])
    db.flush()
    wh_log = WebhookDeliveryLog(webhook_id=webhook.id, event_type="data")
    db.add(wh_log)

    firmware = Firmware(
        organization_id=org.id,
        name="FW",
        version="1.0.0",
        target_device_type="sensor_node",
        file_path="/tmp/fw.bin",
        original_filename="fw.bin",
        file_size_bytes=123,
        checksum_sha256="a" * 64,
        created_by=user.id,
    )
    db.add(firmware)
    db.flush()
    deployment = Deployment(
        organization_id=org.id,
        firmware_id=firmware.id,
        name="Dep 1",
        created_by=user.id,
    )
    db.add(deployment)
    db.flush()
    dep_dev = DeploymentDevice(deployment_id=deployment.id, device_id=device.id)
    db.add(dep_dev)

    db.commit()
    return {
        "org_id": org.id,
        "tenant_id": tenant.id,
        "user_id": user.id,
        "project_id": project.id,
        "gateway_id": gateway.id,
        "device_id": device.id,
        "sensor_id": sensor.id,
        "rule_id": rule.id,
        "alert_id": alert.id,
        "dashboard_id": dashboard.id,
        "widget_id": widget.id,
        "channel_id": channel.id,
        "firmware_id": firmware.id,
        "deployment_id": deployment.id,
        "audit_id": audit.id,
    }


def test_hard_delete_device_removes_device_and_children():
    db = _make_session()
    seeded = _seed_full_hierarchy(db)
    svc = DeviceService()

    res = svc.delete_device(db, seeded["device_id"])
    assert res == {"message": "Device deleted successfully."}

    assert db.get(Device, seeded["device_id"]) is None
    assert db.get(Sensor, seeded["sensor_id"]) is None
    assert db.get(Rule, seeded["rule_id"]) is None
    assert db.scalars(select(DeviceCredential)).all() == []
    assert db.scalars(select(DeviceCommand)).all() == []
    assert db.scalars(select(DeploymentDevice)).all() == []

    # Alert remains for history, with FKs nulled out
    alert = db.get(Alert, seeded["alert_id"])
    assert alert is not None
    assert alert.device_id is None
    assert alert.sensor_id is None
    assert alert.rule_id is None

    listed = svc.list_devices(db, seeded["gateway_id"], DeviceFilter())
    assert listed.total == 0
    assert listed.items == []

    # Same device code can be reused under the gateway after hard delete
    recreated = Device(gateway_id=seeded["gateway_id"], code="DEV1", name="Device Reborn")
    db.add(recreated)
    db.commit()
    assert db.get(Device, recreated.id) is not None


def test_hard_delete_organization_cascades_to_tenants_and_all_children():
    db = _make_session()
    seeded = _seed_full_hierarchy(db)
    org_svc = OrganizationService()
    tenant_svc = TenantService()

    res = org_svc.delete(db, seeded["org_id"])
    assert res == {"message": "Organization deleted successfully."}

    assert db.get(Organization, seeded["org_id"]) is None
    assert db.get(Tenant, seeded["tenant_id"]) is None
    assert db.get(Project, seeded["project_id"]) is None
    assert db.get(Gateway, seeded["gateway_id"]) is None
    assert db.get(Device, seeded["device_id"]) is None
    assert db.get(Sensor, seeded["sensor_id"]) is None
    assert db.get(Rule, seeded["rule_id"]) is None
    assert db.get(Dashboard, seeded["dashboard_id"]) is None
    assert db.get(Widget, seeded["widget_id"]) is None
    assert db.get(Channel, seeded["channel_id"]) is None
    assert db.get(User, seeded["user_id"]) is None
    assert db.get(Deployment, seeded["deployment_id"]) is None
    assert db.get(Firmware, seeded["firmware_id"]) is None

    # Audit log is preserved with user_id set to None
    audit = db.get(AuditLog, seeded["audit_id"])
    assert audit is not None
    assert audit.user_id is None

    tenants = tenant_svc.list_tenants(db, seeded["org_id"], TenantFilter())
    assert tenants.total == 0
    assert tenants.items == []


def test_hard_delete_tenant_gateway_project_sensor_and_ui_items():
    db = _make_session()
    seeded = _seed_full_hierarchy(db)

    # Delete sensor directly
    SensorService().delete_sensor(db, seeded["sensor_id"])
    assert db.get(Sensor, seeded["sensor_id"]) is None
    assert db.get(Rule, seeded["rule_id"]) is None

    # Delete widget & dashboard
    WidgetService(WidgetRepository()).deactivate_widget(db, seeded["widget_id"])
    assert db.get(Widget, seeded["widget_id"]) is None
    DashboardService(DashboardRepository()).deactivate_dashboard(db, seeded["dashboard_id"])
    assert db.get(Dashboard, seeded["dashboard_id"]) is None

    # Delete gateway -> project -> tenant
    GatewayService().delete_gateway(db, seeded["gateway_id"])
    assert db.get(Gateway, seeded["gateway_id"]) is None
    assert db.get(Device, seeded["device_id"]) is None

    ProjectService().delete_project(db, seeded["project_id"])
    assert db.get(Project, seeded["project_id"]) is None
    assert db.get(Channel, seeded["channel_id"]) is None

    TenantService().delete_tenant(db, seeded["tenant_id"])
    assert db.get(Tenant, seeded["tenant_id"]) is None
    assert db.get(User, seeded["user_id"]) is None


def test_hard_delete_succeeds_when_unmigrated_ota_tables_do_not_exist():
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    # Create all tables EXCEPT ota_deployments / ota_deployment_devices
    tables = [
        t
        for name, t in Base.metadata.tables.items()
        if name not in {"ota_deployments", "ota_deployment_devices"}
    ]
    Base.metadata.create_all(bind=engine, tables=tables)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()

    org = Organization(code="ORG2", name="Org Two", email="org2@example.com")
    db.add(org)
    db.flush()
    tenant = Tenant(
        organization_id=org.id, code="TEN2", name="Tenant Two", email="ten2@example.com"
    )
    db.add(tenant)
    db.flush()
    project = Project(tenant_id=tenant.id, code="PRJ2", name="Project Two")
    db.add(project)
    db.flush()
    gateway = Gateway(project_id=project.id, code="GW2", name="Gateway Two")
    db.add(gateway)
    db.flush()
    device = Device(gateway_id=gateway.id, code="DEV2", name="Device Two")
    db.add(device)
    db.commit()

    device_id = device.id
    org_id = org.id
    tenant_id = tenant.id

    DeviceService().delete_device(db, device_id)
    assert db.get(Device, device_id) is None

    OrganizationService().delete(db, org_id)
    assert db.get(Organization, org_id) is None
    assert db.get(Tenant, tenant_id) is None
