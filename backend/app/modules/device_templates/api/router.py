"""
app/modules/device_templates/api/router.py

Lightweight FastAPI REST routers for Phase 5A.3.2-C reusable device templates.

Mounted under /api/v1 with `Depends(get_current_user)` in `app/api/v1/router.py`.
All business rules, authorization, TenantGuard scoping, validation, and
transactional auditing are delegated to the service layer.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope, get_access_scope
from app.core.auth import get_current_user
from app.core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.database.session import get_db
from app.modules.device_templates.schemas.template import (
    DeviceTemplateArchiveRequest,
    DeviceTemplateCreate,
    DeviceTemplateDetail,
    DeviceTemplateDuplicateRequest,
    DeviceTemplateListResponse,
    DeviceTemplateUpdate,
    TemplateAssignmentCreate,
    TemplateAssignmentHistoryResponse,
    TemplateAssignmentResponse,
    TemplatePreviewRequest,
    TemplatePreviewResponse,
    TemplateSensorCreate,
    TemplateSensorResponse,
    TemplateSensorUpdate,
    TemplateVersionCompareResponse,
    TemplateVersionCreate,
    TemplateVersionDeprecateRequest,
    TemplateVersionPublishRequest,
    TemplateVersionResponse,
    TemplateVersionSummary,
    TemplateVersionUpdate,
)
from app.modules.device_templates.schemas.inheritance import (
    DeviceFromTemplateCreateRequest,
    DeviceFromTemplatePreviewRequest,
    DeviceTemplateConfigurationResponse,
    ExistingDeviceTemplateApplyRequest,
    TemplateApplyResultResponse,
    TemplateInheritancePlanResponse,
)
from app.modules.device_templates.schemas.upgrade import (
    DeviceTemplateUpdatesResponse,
    TemplateRollbackApplyRequest,
    TemplateRollbackPreviewRequest,
    TemplateRollbackPreviewResponse,
    TemplateRollbackResultResponse,
    TemplateSnapshotListResponse,
    TemplateUpgradeApplyRequest,
    TemplateUpgradePreviewRequest,
    TemplateUpgradePreviewResponse,
    TemplateUpgradeResultResponse,
)
from app.modules.device_templates.services import (
    DeviceTemplateAssignmentService,
    DeviceTemplateSensorService,
    DeviceTemplateService,
    DeviceTemplateVersionService,
    TemplateInheritanceEngine,
    TemplateUpgradeEngine,
)
from app.modules.users.models.user import User

router = APIRouter(tags=["Device Templates"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client is not None else None


def _user_display_name(user: User) -> str | None:
    first = getattr(user, "first_name", "") or ""
    last = getattr(user, "last_name", "") or ""
    full = f"{first} {last}".strip()
    return full or getattr(user, "name", None) or getattr(user, "email", None)


# ===========================================================================
# TEMPLATE CATALOG
# ===========================================================================

@router.post(
    "/device-templates",
    response_model=DeviceTemplateDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create device template",
    description="Create a reusable project-scoped device template with an automatic initial DRAFT version.",
)
def create_device_template(
    payload: DeviceTemplateCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceTemplateDetail:
    return DeviceTemplateService(db).create_template(
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@router.get(
    "/device-templates",
    response_model=DeviceTemplateListResponse,
    summary="List device templates",
    description="List authorized device templates with search, status, category, protocol filtering, and pagination.",
)
def list_device_templates(
    project_id: str | None = Query(None),
    search: str | None = Query(None),
    template_status: str | None = Query(
        None,
        alias="status",
        pattern="^(ACTIVE|INACTIVE|DEPRECATED|ARCHIVED)$",
    ),
    device_category: str | None = Query(
        None,
        pattern="^(VIRTUAL|EMBEDDED|LINUX|INDUSTRIAL|UNCLASSIFIED)$",
    ),
    protocol: str | None = Query(
        None,
        pattern="^(MQTT|HTTP|COAP|WEBSOCKET|MODBUS_TCP|MODBUS_RTU|OPC_UA)$",
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceTemplateListResponse:
    return DeviceTemplateService(db).list_templates(
        scope,
        project_id=project_id,
        search=search,
        status_filter=template_status,
        device_category=device_category,
        protocol=protocol,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/device-templates/{template_id}",
    response_model=DeviceTemplateDetail,
    summary="Get device template",
)
def get_device_template(
    template_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceTemplateDetail:
    return DeviceTemplateService(db).get_template(template_id, scope)


@router.patch(
    "/device-templates/{template_id}",
    response_model=DeviceTemplateDetail,
    summary="Update device template metadata",
)
def update_device_template(
    template_id: str,
    payload: DeviceTemplateUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceTemplateDetail:
    return DeviceTemplateService(db).update_template(
        template_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@router.post(
    "/device-templates/{template_id}/duplicate",
    response_model=DeviceTemplateDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicate device template into independent draft",
)
def duplicate_device_template(
    template_id: str,
    payload: DeviceTemplateDuplicateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceTemplateDetail:
    return DeviceTemplateService(db).duplicate_template(
        template_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@router.post(
    "/device-templates/{template_id}/archive",
    response_model=DeviceTemplateDetail,
    summary="Archive device template",
    description="Archive a template while preserving all versions, devices, assignments, and telemetry.",
)
def archive_device_template(
    template_id: str,
    request: Request,
    payload: DeviceTemplateArchiveRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceTemplateDetail:
    return DeviceTemplateService(db).archive_template(
        template_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


# ===========================================================================
# TEMPLATE VERSIONS
# ===========================================================================

@router.post(
    "/device-templates/{template_id}/versions",
    response_model=TemplateVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create draft template version",
)
def create_template_version(
    template_id: str,
    payload: TemplateVersionCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateVersionResponse:
    return DeviceTemplateVersionService(db).create_version(
        template_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@router.get(
    "/device-templates/{template_id}/versions",
    response_model=list[TemplateVersionSummary],
    summary="List versions of a device template",
)
def list_template_versions(
    template_id: str,
    version_status: str | None = Query(
        None,
        alias="status",
        pattern="^(DRAFT|PUBLISHED|DEPRECATED)$",
    ),
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> list[TemplateVersionSummary]:
    return DeviceTemplateVersionService(db).list_versions(
        template_id,
        scope,
        status_filter=version_status,
    )


@router.get(
    "/template-versions/{version_id}",
    response_model=TemplateVersionResponse,
    summary="Get template version detail",
)
def get_template_version(
    version_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateVersionResponse:
    return DeviceTemplateVersionService(db).get_version(version_id, scope)


@router.patch(
    "/template-versions/{version_id}",
    response_model=TemplateVersionResponse,
    summary="Update draft template version",
)
def update_template_version(
    version_id: str,
    payload: TemplateVersionUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateVersionResponse:
    return DeviceTemplateVersionService(db).update_version(
        version_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@router.post(
    "/template-versions/{version_id}/publish",
    response_model=TemplateVersionResponse,
    summary="Publish draft template version",
)
def publish_template_version(
    version_id: str,
    request: Request,
    payload: TemplateVersionPublishRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateVersionResponse:
    return DeviceTemplateVersionService(db).publish_version(
        version_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@router.post(
    "/template-versions/{version_id}/deprecate",
    response_model=TemplateVersionResponse,
    summary="Deprecate published template version",
)
def deprecate_template_version(
    version_id: str,
    request: Request,
    payload: TemplateVersionDeprecateRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateVersionResponse:
    return DeviceTemplateVersionService(db).deprecate_version(
        version_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@router.get(
    "/template-versions/{version_id}/compare",
    response_model=TemplateVersionCompareResponse,
    summary="Compare two template versions",
)
def compare_template_versions(
    version_id: str,
    target_version_id: str = Query(
        ...,
        min_length=1,
        max_length=36,
        description="Target template version UUID to compare against.",
    ),
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateVersionCompareResponse:
    return DeviceTemplateVersionService(db).compare_versions(
        version_id,
        target_version_id,
        scope,
    )


# ===========================================================================
# TEMPLATE SENSORS
# ===========================================================================

@router.post(
    "/template-versions/{version_id}/sensors",
    response_model=TemplateSensorResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add sensor definition to draft template version",
)
def add_template_sensor(
    version_id: str,
    payload: TemplateSensorCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateSensorResponse:
    return DeviceTemplateSensorService(db).add_sensor(
        version_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@router.get(
    "/template-versions/{version_id}/sensors",
    response_model=list[TemplateSensorResponse],
    summary="List sensor definitions for a template version",
)
def list_template_sensors(
    version_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> list[TemplateSensorResponse]:
    return DeviceTemplateSensorService(db).list_sensors(version_id, scope)


@router.patch(
    "/template-sensors/{sensor_id}",
    response_model=TemplateSensorResponse,
    summary="Update sensor definition on draft template version",
)
def update_template_sensor(
    sensor_id: str,
    payload: TemplateSensorUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateSensorResponse:
    return DeviceTemplateSensorService(db).update_sensor(
        sensor_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@router.delete(
    "/template-sensors/{sensor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove sensor definition from draft template version",
)
def delete_template_sensor(
    sensor_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> None:
    DeviceTemplateSensorService(db).remove_sensor(
        sensor_id,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )
    return None


# ===========================================================================
# DEVICE CREATION FROM TEMPLATE (Static routes MUST precede /devices/{id})
# ===========================================================================

@router.post(
    "/devices/from-template/preview",
    response_model=TemplateInheritancePlanResponse,
    summary="Preview creating a new device from a published template",
    description="Read-only preview of inherited sensors, protocol defaults, capabilities, conflicts, and fingerprint.",
)
def preview_device_from_template(
    payload: DeviceFromTemplatePreviewRequest,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateInheritancePlanResponse:
    return TemplateInheritanceEngine(db).preview_new_device(payload, scope)


@router.post(
    "/devices/from-template",
    response_model=TemplateApplyResultResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new device from a published template version",
    description=(
        "Atomically creates an INACTIVE/PENDING device with inherited sensors, protocol defaults, "
        "and capabilities. Does NOT issue credentials, activate the device, or synchronize PC2."
    ),
)
def create_device_from_template(
    payload: DeviceFromTemplateCreateRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key", max_length=128),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateApplyResultResponse:
    result, created = TemplateInheritanceEngine(db).create_device_from_template(
        payload,
        scope,
        idempotency_key=idempotency_key,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return result


# ===========================================================================
# DEVICE TEMPLATE PREVIEW, APPLY, CONFIGURATION & ASSIGNMENTS
# ===========================================================================

@router.post(
    "/devices/{device_id}/template-apply",
    response_model=TemplateApplyResultResponse,
    summary="Apply a published template version to an existing device",
    description=(
        "Atomically instantiates missing sensors, merges reusable protocol defaults and capabilities, "
        "and marks the active assignment APPLIED. Preserves custom sensors, credentials, enrollment "
        "status, and telemetry. Does NOT synchronize runtime PC2."
    ),
)
def apply_device_template(
    device_id: str,
    payload: ExistingDeviceTemplateApplyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateApplyResultResponse:
    result, applied = TemplateInheritanceEngine(db).apply_to_existing_device(
        device_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )
    if not applied:
        response.status_code = status.HTTP_200_OK
    return result


@router.get(
    "/devices/{device_id}/template-configuration",
    response_model=DeviceTemplateConfigurationResponse,
    summary="Get device template application state and sensor provenance",
)
def get_device_template_configuration(
    device_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceTemplateConfigurationResponse:
    return TemplateInheritanceEngine(db).get_device_template_configuration(device_id, scope)

@router.post(
    "/devices/{device_id}/template-preview",
    response_model=TemplatePreviewResponse,
    summary="Preview template configuration for a device",
    description="Read-only preview of inherited configuration without mutating device state or database rows.",
)
def preview_device_template(
    device_id: str,
    payload: TemplatePreviewRequest,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplatePreviewResponse:
    return DeviceTemplateAssignmentService(db).preview_assignment(
        device_id,
        payload,
        scope,
    )


@router.post(
    "/devices/{device_id}/template-assignment",
    response_model=TemplateAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Assign published template version to device",
    description=(
        "Phase 5A.3.2-C manages template association metadata only. "
        "Does not overwrite existing device sensors, runtime config, credentials, or telemetry."
    ),
)
def assign_device_template(
    device_id: str,
    payload: TemplateAssignmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateAssignmentResponse:
    return DeviceTemplateAssignmentService(db).assign_template(
        device_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@router.get(
    "/devices/{device_id}/template-assignment",
    response_model=TemplateAssignmentResponse | None,
    summary="Get active template assignment for a device",
)
def get_device_template_assignment(
    device_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateAssignmentResponse | None:
    return DeviceTemplateAssignmentService(db).get_current_assignment(device_id, scope)


@router.get(
    "/devices/{device_id}/template-history",
    response_model=TemplateAssignmentHistoryResponse,
    summary="Get template assignment history for a device",
)
def get_device_template_history(
    device_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateAssignmentHistoryResponse:
    return DeviceTemplateAssignmentService(db).get_assignment_history(
        device_id,
        scope,
        page=page,
        page_size=page_size,
    )


# ===========================================================================
# PHASE 5A.3.2-F — VERSION UPGRADES, SNAPSHOTS & CONTROLLED ROLLBACK
# ===========================================================================

@router.get(
    "/devices/{device_id}/template-updates",
    response_model=DeviceTemplateUpdatesResponse,
    summary="Check for published template updates for a device",
    description="Read-only check comparing the device's applied template version against newer published versions.",
)
def get_device_template_updates(
    device_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceTemplateUpdatesResponse:
    return TemplateUpgradeEngine(db).get_available_updates(device_id, scope)


@router.post(
    "/devices/{device_id}/template-upgrade/preview",
    response_model=TemplateUpgradePreviewResponse,
    summary="Preview upgrading a device to another published template version",
    description="Read-only comparison with zero DB mutation. Returns sensor diffs, preserved properties, conflicts, and fingerprint.",
)
def preview_device_template_upgrade(
    device_id: str,
    payload: TemplateUpgradePreviewRequest,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateUpgradePreviewResponse:
    return TemplateUpgradeEngine(db).preview_upgrade(device_id, payload, scope)


@router.post(
    "/devices/{device_id}/template-upgrade",
    response_model=TemplateUpgradeResultResponse,
    summary="Upgrade a device to another published template version",
    description=(
        "Atomically captures a secret-free PRE_UPGRADE snapshot, applies approved sensor and "
        "configuration changes while preserving connection settings, credentials, manual sensors, "
        "and historical telemetry, supersedes the old assignment, and records audit logs."
    ),
)
def apply_device_template_upgrade(
    device_id: str,
    payload: TemplateUpgradeApplyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateUpgradeResultResponse:
    result, applied = TemplateUpgradeEngine(db).apply_upgrade(
        device_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )
    if not applied:
        response.status_code = status.HTTP_200_OK
    return result


@router.post(
    "/devices/{device_id}/template-rollback/preview",
    response_model=TemplateRollbackPreviewResponse,
    summary="Preview rolling back a device to a configuration snapshot",
    description="Read-only rollback preview showing sensors to deactivate, reactivate, restore, and preserve.",
)
def preview_device_template_rollback(
    device_id: str,
    payload: TemplateRollbackPreviewRequest,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateRollbackPreviewResponse:
    return TemplateUpgradeEngine(db).preview_rollback(device_id, payload, scope)


@router.post(
    "/devices/{device_id}/template-rollback",
    response_model=TemplateRollbackResultResponse,
    summary="Roll back a device to a previous configuration snapshot",
    description=(
        "Atomically captures a PRE_ROLLBACK snapshot, safely deactivates sensors introduced after "
        "the target snapshot, restores previous template sensors and version assignment, and "
        "preserves telemetry, credentials, manual sensors, and connection settings."
    ),
)
def apply_device_template_rollback(
    device_id: str,
    payload: TemplateRollbackApplyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateRollbackResultResponse:
    result, applied = TemplateUpgradeEngine(db).apply_rollback(
        device_id,
        payload,
        scope,
        actor_id=getattr(current_user, "id", None),
        actor_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )
    if not applied:
        response.status_code = status.HTTP_200_OK
    return result


@router.get(
    "/devices/{device_id}/template-snapshots",
    response_model=TemplateSnapshotListResponse,
    summary="List configuration snapshots for a device",
    description="Paginated list of secret-free configuration snapshots captured before upgrades and rollbacks.",
)
def list_device_template_snapshots(
    device_id: str,
    snapshot_type: str | None = Query(
        None,
        pattern="^(PRE_UPGRADE|PRE_ROLLBACK|MANUAL)$",
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TemplateSnapshotListResponse:
    return TemplateUpgradeEngine(db).list_snapshots(
        device_id,
        scope,
        page=page,
        page_size=page_size,
        snapshot_type=snapshot_type,
    )
