"""
app/modules/device_templates/services/common.py

Shared authorization checks, transactional audit logging, UTC helpers, and
ORM-to-schema builders for the device_templates service layer.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope
from app.core.permissions import Role, has_permission
from app.modules.administration.models.audit_log import AuditLog
from app.modules.device_templates.constants import (
    AUDIT_MODULE_DEVICE_TEMPLATES,
    TEMPLATE_VERSION_STATUS_PUBLISHED,
)
from app.modules.device_templates.models.device_template import DeviceTemplate
from app.modules.device_templates.models.device_template_assignment import (
    DeviceTemplateAssignment,
)
from app.modules.device_templates.models.device_template_sensor import (
    DeviceTemplateSensor,
)
from app.modules.device_templates.models.device_template_version import (
    DeviceTemplateVersion,
)
from app.modules.device_templates.schemas.template import (
    DeviceTemplateDetail,
    DeviceTemplateSummary,
    TemplateAssignmentResponse,
    TemplateSensorResponse,
    TemplateVersionResponse,
    TemplateVersionSummary,
)
from app.modules.device_templates.validators.security import sanitize_audit_details


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def require_template_admin(scope: AccessScope) -> None:
    """Restrict template mutations to authorized administrators."""
    if scope.role not in {Role.SUPER_ADMIN.value, Role.ORG_ADMIN.value}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators are allowed to manage device templates.",
        )


def require_template_read(scope: AccessScope) -> None:
    """Enforce existing project read permissions for template read access."""
    if not (
        has_permission(scope.role, "project:read")
        or has_permission(scope.role, "view:projects")
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view device templates.",
        )


def record_template_audit(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None,
    user_id: str | None = None,
    user_name: str | None = None,
    ip_address: str | None = None,
    status_str: str = "Success",
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """
    Append a template AuditLog record inside the caller's active transaction.

    Intentionally does NOT commit or swallow exceptions so audit records and
    mutations succeed or roll back atomically.
    """
    entry = AuditLog(
        user_id=user_id,
        user_name=user_name,
        action=action,
        module=AUDIT_MODULE_DEVICE_TEMPLATES,
        resource_type=resource_type,
        resource_id=resource_id,
        status=status_str,
        details=sanitize_audit_details(details),
        ip_address=ip_address,
    )
    db.add(entry)
    return entry


def sensor_to_response(sensor: DeviceTemplateSensor) -> TemplateSensorResponse:
    return TemplateSensorResponse(
        id=sensor.id,
        template_version_id=sensor.template_version_id,
        code=sensor.code,
        name=sensor.name,
        sensor_type=sensor.sensor_type,
        unit=sensor.unit,
        data_type=sensor.data_type,
        min_value=sensor.min_value,
        max_value=sensor.max_value,
        default_value=sensor.default_value,
        sampling_interval=sensor.sampling_interval,
        calibration_scale=sensor.calibration_scale,
        calibration_offset=sensor.calibration_offset,
        register_mapping=sensor.register_mapping,
        is_required=bool(sensor.is_required),
        display_order=sensor.display_order,
        is_active=bool(sensor.is_active),
        created_at=sensor.created_at,
        updated_at=sensor.updated_at,
    )


def version_to_summary(
    version: DeviceTemplateVersion,
    *,
    sensor_count: int | None = None,
) -> TemplateVersionSummary:
    count = sensor_count if sensor_count is not None else len(version.sensors or [])
    return TemplateVersionSummary(
        id=version.id,
        template_id=version.template_id,
        version_number=version.version_number,
        version_label=version.version_label,
        connectivity_protocol=version.connectivity_protocol,
        gateway_transport_protocol=version.gateway_transport_protocol,
        management_method=version.management_method,
        status=version.status,
        sensor_count=count,
        published_at=version.published_at,
        published_by=version.published_by,
        change_notes=version.change_notes,
        is_active=bool(version.is_active),
        created_at=version.created_at,
        updated_at=version.updated_at,
    )


def version_to_response(version: DeviceTemplateVersion) -> TemplateVersionResponse:
    sensors = sorted(
        list(version.sensors or []),
        key=lambda s: (s.display_order, s.code),
    )
    return TemplateVersionResponse(
        id=version.id,
        template_id=version.template_id,
        version_number=version.version_number,
        version_label=version.version_label,
        connectivity_protocol=version.connectivity_protocol,
        gateway_transport_protocol=version.gateway_transport_protocol,
        management_method=version.management_method,
        status=version.status,
        sensor_count=len(sensors),
        published_at=version.published_at,
        published_by=version.published_by,
        change_notes=version.change_notes,
        protocol_config=version.protocol_config,
        capabilities=version.capabilities,
        metadata_schema=version.metadata_schema,
        sensors=[sensor_to_response(s) for s in sensors],
        is_active=bool(version.is_active),
        created_at=version.created_at,
        updated_at=version.updated_at,
    )


def _compute_template_rollups(template: DeviceTemplate) -> dict[str, Any]:
    versions = sorted(
        list(template.versions or []),
        key=lambda v: v.version_number,
        reverse=True,
    )
    latest = versions[0] if versions else None
    latest_pub = next(
        (v for v in versions if v.status == TEMPLATE_VERSION_STATUS_PUBLISHED),
        None,
    )
    return {
        "version_count": len(versions),
        "latest_version_id": latest.id if latest else None,
        "latest_version_number": latest.version_number if latest else None,
        "latest_version_label": latest.version_label if latest else None,
        "latest_version_status": latest.status if latest else None,
        "latest_connectivity_protocol": latest.connectivity_protocol if latest else None,
        "published_version_id": latest_pub.id if latest_pub else None,
        "published_version_label": latest_pub.version_label if latest_pub else None,
        "ordered_versions": versions,
    }


def template_to_summary(template: DeviceTemplate) -> DeviceTemplateSummary:
    rollups = _compute_template_rollups(template)
    return DeviceTemplateSummary(
        id=template.id,
        project_id=template.project_id,
        code=template.code,
        name=template.name,
        description=template.description,
        device_category=template.device_category,
        manufacturer=template.manufacturer,
        model=template.model,
        status=template.status,
        created_by=template.created_by,
        version_count=rollups["version_count"],
        latest_version_id=rollups["latest_version_id"],
        latest_version_number=rollups["latest_version_number"],
        latest_version_label=rollups["latest_version_label"],
        latest_version_status=rollups["latest_version_status"],
        latest_connectivity_protocol=rollups["latest_connectivity_protocol"],
        published_version_id=rollups["published_version_id"],
        published_version_label=rollups["published_version_label"],
        is_active=bool(template.is_active),
        created_at=template.created_at,
        updated_at=template.updated_at,
    )


def template_to_detail(
    template: DeviceTemplate,
    *,
    sensor_counts: dict[str, int] | None = None,
) -> DeviceTemplateDetail:
    rollups = _compute_template_rollups(template)
    counts = sensor_counts or {}
    return DeviceTemplateDetail(
        id=template.id,
        project_id=template.project_id,
        code=template.code,
        name=template.name,
        description=template.description,
        device_category=template.device_category,
        manufacturer=template.manufacturer,
        model=template.model,
        status=template.status,
        created_by=template.created_by,
        version_count=rollups["version_count"],
        latest_version_id=rollups["latest_version_id"],
        latest_version_number=rollups["latest_version_number"],
        latest_version_label=rollups["latest_version_label"],
        latest_version_status=rollups["latest_version_status"],
        latest_connectivity_protocol=rollups["latest_connectivity_protocol"],
        published_version_id=rollups["published_version_id"],
        published_version_label=rollups["published_version_label"],
        versions=[
            version_to_summary(v, sensor_count=counts.get(v.id))
            for v in rollups["ordered_versions"]
        ],
        is_active=bool(template.is_active),
        created_at=template.created_at,
        updated_at=template.updated_at,
    )


def assignment_to_response(
    assignment: DeviceTemplateAssignment,
) -> TemplateAssignmentResponse:
    version = assignment.template_version
    template = version.template
    app_status = getattr(assignment, "application_status", None) or "ASSIGNED_ONLY"
    is_applied = app_status == "APPLIED"
    return TemplateAssignmentResponse(
        id=assignment.id,
        device_id=assignment.device_id,
        template_version_id=assignment.template_version_id,
        template_id=template.id,
        template_code=template.code,
        template_name=template.name,
        template_status=template.status,
        version_number=version.version_number,
        version_label=version.version_label,
        version_status=version.status,
        connectivity_protocol=version.connectivity_protocol,
        assigned_by=assignment.assigned_by,
        assigned_at=assignment.assigned_at,
        assignment_source=assignment.assignment_source,
        status=assignment.status,
        ended_at=assignment.ended_at,
        assignment_mode="APPLIED_TO_DATABASE" if is_applied else "METADATA_ONLY",
        applied_to_runtime=False,
        application_status=app_status,
        configuration_applied=is_applied,
        runtime_synchronized=False,
        applied_at=getattr(assignment, "applied_at", None),
        applied_by=getattr(assignment, "applied_by", None),
        configuration_fingerprint=getattr(assignment, "configuration_fingerprint", None),
        applied_summary=getattr(assignment, "applied_summary", None),
        runtime_config_note=(
            "Configuration instantiated in PC1 database only. Runtime synchronization to PC2 is deferred."
            if is_applied
            else "Phase 5A.3.2-C records template association metadata only. Device sensors, runtime configuration, credentials, and telemetry are not modified."
        ),
        is_active=bool(assignment.is_active),
        created_at=assignment.created_at,
        updated_at=assignment.updated_at,
    )
