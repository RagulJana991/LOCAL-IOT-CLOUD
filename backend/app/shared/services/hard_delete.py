"""
app/shared/services/hard_delete.py

Cascading hard-delete helpers for the platform resource hierarchy.

Deletes dependent records bottom-up so relational foreign-key constraints
(including RESTRICT / non-cascading FKs on sensors, rules, channels,
audit_logs, and OTA deployments) are respected without leaving orphans.
"""

from __future__ import annotations

from typing import Sequence

from sqlalchemy import delete, inspect, select, update
from sqlalchemy.orm import Session

from app.modules.administration.models.audit_log import AuditLog
from app.modules.alerts.models.alert import Alert
from app.modules.auth.models.api_key import ApiKey
from app.modules.auth.models.login_history import LoginHistory
from app.modules.auth.models.password_history import PasswordHistory
from app.modules.auth.models.user_session import UserSession
from app.modules.auth.models.verification_token import VerificationToken
from app.modules.channels.models.channel import (
    Channel,
    ChannelApiKey,
    ChannelField,
    ChannelWebhook,
    WebhookDeliveryLog,
)
from app.modules.commands.models.command import DeviceCommand
from app.modules.dashboards.models.dashboard import Dashboard
from app.modules.device_provisioning.models.device_agent import DeviceAgent
from app.modules.device_provisioning.models.device_connection import DeviceConnection
from app.modules.device_provisioning.models.device_enrollment import (
    DeviceEnrollment,
    DeviceEnrollmentToken,
)
from app.modules.device_templates.models.device_template import DeviceTemplate
from app.modules.device_templates.models.device_template_assignment import (
    DeviceTemplateAssignment,
)
from app.modules.device_templates.models.device_template_snapshot import (
    DeviceTemplateSnapshot,
)
from app.modules.device_templates.models.device_template_sensor import DeviceTemplateSensor
from app.modules.device_templates.models.device_template_version import (
    DeviceTemplateVersion,
)
from app.modules.device_provisioning.models.hardware_component import HardwareComponent
from app.modules.device_provisioning.models.provisioning_job import ProvisioningJob
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_capability import DeviceCapability
from app.modules.devices.models.device_credential import DeviceCredential
from app.modules.devices.models.device_protocol_config import DeviceProtocolConfig
from app.modules.gateways.models.gateway import Gateway
from app.modules.notifications.models.notification import (
    Notification,
    UserNotificationPreference,
)
from app.modules.organizations.models.organization import Organization
from app.modules.ota.models.deployment import Deployment
from app.modules.ota.models.deployment_device import DeploymentDevice
from app.modules.ota.models.firmware import Firmware
from app.modules.projects.models.project import Project
from app.modules.rules.models.rule import Rule
from app.modules.sensors.models.sensor import Sensor
from app.modules.tenants.models.tenant import Tenant
from app.modules.users.models.user import User
from app.modules.widgets.models.widget import Widget


def _table_exists(db: Session, model) -> bool:
    """Return True if the model's backing table exists in the connected database."""
    return inspect(db.connection()).has_table(model.__tablename__)


def _scalar_ids(db: Session, model, column, condition) -> list[str]:
    if not _table_exists(db, model):
        return []
    return list(db.scalars(select(column).where(condition)).all())


def _safe_delete(db: Session, model, condition) -> None:
    if _table_exists(db, model):
        db.execute(delete(model).where(condition))


def _safe_nullify(db: Session, model, column, condition) -> None:
    if _table_exists(db, model):
        db.execute(update(model).where(condition).values({column.key: None}))


def delete_rules_by_ids(db: Session, rule_ids: Sequence[str]) -> None:
    """Hard-delete rules and clear nullable rule_id references on alerts."""
    ids = list(rule_ids)
    if not ids:
        return
    _safe_nullify(db, Alert, Alert.rule_id, Alert.rule_id.in_(ids))
    _safe_delete(db, Rule, Rule.id.in_(ids))


def delete_sensors_by_ids(db: Session, sensor_ids: Sequence[str]) -> None:
    """Hard-delete sensors, their rules, and clear nullable alert references."""
    ids = list(sensor_ids)
    if not ids:
        return
    rule_ids = _scalar_ids(db, Rule, Rule.id, Rule.sensor_id.in_(ids))
    delete_rules_by_ids(db, rule_ids)
    _safe_nullify(db, Alert, Alert.sensor_id, Alert.sensor_id.in_(ids))
    _safe_delete(db, Sensor, Sensor.id.in_(ids))


def delete_devices_by_ids(db: Session, device_ids: Sequence[str]) -> None:
    """Hard-delete devices and all device-scoped sensors, credentials, jobs, and commands."""
    ids = list(device_ids)
    if not ids:
        return
    sensor_ids = _scalar_ids(db, Sensor, Sensor.id, Sensor.device_id.in_(ids))
    delete_sensors_by_ids(db, sensor_ids)
    _safe_nullify(db, Alert, Alert.device_id, Alert.device_id.in_(ids))
    _safe_nullify(db, DeviceEnrollment, DeviceEnrollment.device_id, DeviceEnrollment.device_id.in_(ids))
    for model in (
        DeviceCredential,
        DeviceProtocolConfig,
        DeviceCapability,
        DeviceConnection,
        DeviceCommand,
        DeviceAgent,
        HardwareComponent,
        ProvisioningJob,
        DeploymentDevice,
        DeviceTemplateSnapshot,
        DeviceTemplateAssignment,
    ):
        _safe_delete(db, model, model.device_id.in_(ids))
    _safe_delete(db, Device, Device.id.in_(ids))


def delete_gateways_by_ids(db: Session, gateway_ids: Sequence[str]) -> None:
    """Hard-delete gateways and all nested devices."""
    ids = list(gateway_ids)
    if not ids:
        return
    device_ids = _scalar_ids(db, Device, Device.id, Device.gateway_id.in_(ids))
    delete_devices_by_ids(db, device_ids)
    _safe_delete(db, DeviceEnrollment, DeviceEnrollment.gateway_id.in_(ids))
    _safe_delete(db, DeviceEnrollmentToken, DeviceEnrollmentToken.gateway_id.in_(ids))
    _safe_delete(db, Gateway, Gateway.id.in_(ids))


def delete_channels_by_ids(db: Session, channel_ids: Sequence[str]) -> None:
    """Hard-delete channels and their fields, API keys, webhooks, and delivery logs."""
    ids = list(channel_ids)
    if not ids:
        return
    webhook_ids = _scalar_ids(
        db, ChannelWebhook, ChannelWebhook.id, ChannelWebhook.channel_id.in_(ids)
    )
    if webhook_ids:
        _safe_delete(
            db, WebhookDeliveryLog, WebhookDeliveryLog.webhook_id.in_(webhook_ids)
        )
        _safe_delete(db, ChannelWebhook, ChannelWebhook.id.in_(webhook_ids))
    _safe_delete(db, ChannelField, ChannelField.channel_id.in_(ids))
    _safe_delete(db, ChannelApiKey, ChannelApiKey.channel_id.in_(ids))
    _safe_delete(db, Channel, Channel.id.in_(ids))


def delete_dashboards_by_ids(db: Session, dashboard_ids: Sequence[str]) -> None:
    """Hard-delete dashboards and their widgets."""
    ids = list(dashboard_ids)
    if not ids:
        return
    _safe_delete(db, Widget, Widget.dashboard_id.in_(ids))
    _safe_delete(db, Dashboard, Dashboard.id.in_(ids))


def delete_projects_by_ids(db: Session, project_ids: Sequence[str]) -> None:
    """Hard-delete projects and all nested gateways, rules, dashboards, and channels."""
    ids = list(project_ids)
    if not ids:
        return
    gateway_ids = _scalar_ids(db, Gateway, Gateway.id, Gateway.project_id.in_(ids))
    delete_gateways_by_ids(db, gateway_ids)

    rule_ids = _scalar_ids(db, Rule, Rule.id, Rule.project_id.in_(ids))
    delete_rules_by_ids(db, rule_ids)

    dashboard_ids = _scalar_ids(
        db, Dashboard, Dashboard.id, Dashboard.project_id.in_(ids)
    )
    delete_dashboards_by_ids(db, dashboard_ids)

    channel_ids = _scalar_ids(db, Channel, Channel.id, Channel.project_id.in_(ids))
    delete_channels_by_ids(db, channel_ids)

    _safe_delete(db, DeviceEnrollment, DeviceEnrollment.project_id.in_(ids))
    _safe_delete(db, DeviceEnrollmentToken, DeviceEnrollmentToken.project_id.in_(ids))

    # Delete project-scoped templates after devices, assignments, and enrollment history
    # belonging to the project have been removed. Any external reference remains protected
    # by ON DELETE RESTRICT foreign keys.
    template_ids = _scalar_ids(
        db, DeviceTemplate, DeviceTemplate.id, DeviceTemplate.project_id.in_(ids)
    )
    if template_ids:
        version_ids = _scalar_ids(
            db,
            DeviceTemplateVersion,
            DeviceTemplateVersion.id,
            DeviceTemplateVersion.template_id.in_(template_ids),
        )
        if version_ids:
            _safe_delete(
                db,
                DeviceTemplateSensor,
                DeviceTemplateSensor.template_version_id.in_(version_ids),
            )
            _safe_delete(
                db, DeviceTemplateVersion, DeviceTemplateVersion.id.in_(version_ids)
            )
        _safe_delete(db, DeviceTemplate, DeviceTemplate.id.in_(template_ids))

    _safe_delete(db, Project, Project.id.in_(ids))


def delete_users_by_ids(db: Session, user_ids: Sequence[str]) -> None:
    """Hard-delete users and clean up audit logs, owned channels, sessions, and notifications."""
    ids = list(user_ids)
    if not ids:
        return
    _safe_nullify(db, AuditLog, AuditLog.user_id, AuditLog.user_id.in_(ids))
    _safe_nullify(db, DeviceEnrollmentToken, DeviceEnrollmentToken.created_by, DeviceEnrollmentToken.created_by.in_(ids))
    _safe_nullify(db, DeviceTemplate, DeviceTemplate.created_by, DeviceTemplate.created_by.in_(ids))
    _safe_nullify(db, DeviceTemplateVersion, DeviceTemplateVersion.published_by, DeviceTemplateVersion.published_by.in_(ids))
    _safe_nullify(db, DeviceTemplateAssignment, DeviceTemplateAssignment.assigned_by, DeviceTemplateAssignment.assigned_by.in_(ids))
    _safe_nullify(db, DeviceTemplateAssignment, DeviceTemplateAssignment.applied_by, DeviceTemplateAssignment.applied_by.in_(ids))
    _safe_nullify(db, DeviceTemplateSnapshot, DeviceTemplateSnapshot.created_by, DeviceTemplateSnapshot.created_by.in_(ids))
    _safe_nullify(db, DeviceTemplateSnapshot, DeviceTemplateSnapshot.restored_by, DeviceTemplateSnapshot.restored_by.in_(ids))
    _safe_nullify(db, Deployment, Deployment.created_by, Deployment.created_by.in_(ids))
    _safe_nullify(db, Firmware, Firmware.created_by, Firmware.created_by.in_(ids))

    channel_ids = _scalar_ids(db, Channel, Channel.id, Channel.owner_id.in_(ids))
    delete_channels_by_ids(db, channel_ids)

    for model in (
        UserSession,
        LoginHistory,
        PasswordHistory,
        VerificationToken,
        Notification,
        UserNotificationPreference,
    ):
        _safe_delete(db, model, model.user_id.in_(ids))
    _safe_delete(db, User, User.id.in_(ids))


def delete_tenants_by_ids(db: Session, tenant_ids: Sequence[str]) -> None:
    """Hard-delete tenants and all nested projects, tenant users, and API keys."""
    ids = list(tenant_ids)
    if not ids:
        return
    project_ids = _scalar_ids(db, Project, Project.id, Project.tenant_id.in_(ids))
    delete_projects_by_ids(db, project_ids)

    user_ids = _scalar_ids(db, User, User.id, User.tenant_id.in_(ids))
    delete_users_by_ids(db, user_ids)

    _safe_delete(db, ApiKey, ApiKey.tenant_id.in_(ids))
    _safe_delete(db, Tenant, Tenant.id.in_(ids))


def delete_organizations_by_ids(db: Session, organization_ids: Sequence[str]) -> None:
    """Hard-delete organizations and all nested tenants, users, OTA deployments, firmwares, and API keys."""
    ids = list(organization_ids)
    if not ids:
        return
    tenant_ids = _scalar_ids(db, Tenant, Tenant.id, Tenant.organization_id.in_(ids))
    delete_tenants_by_ids(db, tenant_ids)

    user_ids = _scalar_ids(db, User, User.id, User.organization_id.in_(ids))
    delete_users_by_ids(db, user_ids)

    # Delete OTA deployments before firmwares because ota_deployments.firmware_id uses RESTRICT.
    deployment_ids = _scalar_ids(
        db, Deployment, Deployment.id, Deployment.organization_id.in_(ids)
    )
    if deployment_ids:
        _safe_delete(
            db, DeploymentDevice, DeploymentDevice.deployment_id.in_(deployment_ids)
        )
        _safe_delete(db, Deployment, Deployment.id.in_(deployment_ids))

    _safe_delete(db, Firmware, Firmware.organization_id.in_(ids))
    _safe_delete(db, ApiKey, ApiKey.organization_id.in_(ids))
    _safe_delete(db, Organization, Organization.id.in_(ids))
