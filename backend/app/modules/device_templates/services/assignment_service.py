"""
app/modules/device_templates/services/assignment_service.py

Template preview and metadata-only assignment service (Phase 5A.3.2-C).

Important scope boundary:
    Phase 5A.3.2-C assignments manage template association metadata ONLY.
    Device sensors, runtime configuration, credentials, and telemetry are NOT
    modified automatically. Full sensor instantiation and configuration
    inheritance belong to Phase 5A.3.2-E.
"""

from __future__ import annotations

from math import ceil

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope
from app.core.tenant_guard import TenantGuard
from app.modules.device_templates.constants import (
    ASSIGNMENT_STATUS_ACTIVE,
    ASSIGNMENT_STATUS_SUPERSEDED,
    AUDIT_TEMPLATE_ASSIGNED,
    AUDIT_TEMPLATE_ASSIGNMENT_SUPERSEDED,
    DEPLOYMENT_SEPARATED_FIELDS,
    TEMPLATE_STATUS_ARCHIVED,
    TEMPLATE_VERSION_STATUS_PUBLISHED,
)
from app.modules.device_templates.models.device_template_assignment import (
    DeviceTemplateAssignment,
)
from app.modules.device_templates.repositories.assignment_repository import (
    DeviceTemplateAssignmentRepository,
)
from app.modules.device_templates.repositories.sensor_repository import (
    DeviceTemplateSensorRepository,
)
from app.modules.device_templates.repositories.template_repository import (
    DeviceTemplateRepository,
    _apply_for_update,
)
from app.modules.device_templates.repositories.version_repository import (
    DeviceTemplateVersionRepository,
)
from app.modules.device_templates.schemas.template import (
    ProposedTemplateConfiguration,
    TemplateAssignmentCreate,
    TemplateAssignmentHistoryResponse,
    TemplateAssignmentResponse,
    TemplatePreviewRequest,
    TemplatePreviewResponse,
)
from app.modules.device_templates.services.common import (
    assignment_to_response,
    record_template_audit,
    require_template_admin,
    require_template_read,
    sensor_to_response,
    utcnow,
)
from app.modules.devices.models.device import Device
from app.modules.gateways.models.gateway import Gateway


class DeviceTemplateAssignmentService:
    def __init__(self, db: Session):
        self.db = db
        self.template_repo = DeviceTemplateRepository(db)
        self.version_repo = DeviceTemplateVersionRepository(db)
        self.sensor_repo = DeviceTemplateSensorRepository(db)
        self.assignment_repo = DeviceTemplateAssignmentRepository(db)

    def _lock_device(self, device_id: str) -> Device:
        stmt = select(Device).where(Device.id == device_id)
        stmt = _apply_for_update(stmt, self.db, True)
        device = self.db.scalar(stmt)
        if device is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Resource not found.",
            )
        return device

    def preview_assignment(
        self,
        device_id: str,
        payload: TemplatePreviewRequest,
        scope: AccessScope,
    ) -> TemplatePreviewResponse:
        """
        Preview inherited template configuration for a device with ZERO DB mutation.
        """
        require_template_read(scope)
        device = TenantGuard.device(self.db, device_id, scope)
        version = TenantGuard.device_template_version(
            self.db,
            payload.template_version_id,
            scope,
        )
        template = self.template_repo.get_by_id(version.template_id)
        assert template is not None
        gateway = self.db.get(Gateway, device.gateway_id)
        assert gateway is not None

        blocking_issues: list[str] = []
        warnings: list[str] = []

        if gateway.project_id != template.project_id:
            blocking_issues.append(
                "Cross-project mismatch: device and template version belong to different projects."
            )
        if template.status == TEMPLATE_STATUS_ARCHIVED:
            blocking_issues.append("Template is ARCHIVED and cannot be assigned.")
        if version.status != TEMPLATE_VERSION_STATUS_PUBLISHED:
            blocking_issues.append(
                f"Template version is '{version.status}'; only PUBLISHED versions can be assigned."
            )

        dev_proto = (device.connectivity_protocol or "").upper()
        ver_proto = (version.connectivity_protocol or "").upper()
        if dev_proto != ver_proto:
            blocking_issues.append(
                f"Protocol mismatch: device uses '{dev_proto}', template version uses '{ver_proto}'."
            )

        sensors = self.sensor_repo.list_by_version(version.id)
        if not sensors:
            warnings.append("Template version defines no sensors.")
        warnings.append(
            "Preview only: assigning a template in Phase 5A.3.2-C records association metadata "
            "and does not overwrite existing device sensors, runtime config, credentials, or telemetry."
        )

        from app.modules.device_templates.schemas.inheritance import DeploymentConfigInput
        from app.modules.device_templates.services.inheritance_engine import (
            TemplateInheritanceEngine,
        )

        dep_input = DeploymentConfigInput.model_validate(payload.deployment or {})
        plan = TemplateInheritanceEngine(self.db).preview_existing_device(
            device_id,
            payload.template_version_id,
            dep_input,
            scope,
        )
        active = self.assignment_repo.get_active_for_device(device.id)
        return TemplatePreviewResponse(
            device_id=device.id,
            device_code=device.code,
            device_name=device.name,
            device_protocol=dev_proto,
            project_id=gateway.project_id,
            gateway_id=gateway.id,
            template_id=template.id,
            template_code=template.code,
            template_name=template.name,
            template_status=template.status,
            template_version_id=version.id,
            version_number=version.version_number,
            version_label=version.version_label,
            version_status=version.status,
            compatible=len(blocking_issues) == 0,
            blocking_issues=blocking_issues,
            warnings=plan.warnings,
            config_state="PREVIEW_ONLY",
            applied_to_runtime=False,
            mutated=False,
            current_assignment_version_id=(
                active.template_version_id if active else None
            ),
            proposed_configuration=ProposedTemplateConfiguration(
                connectivity_protocol=version.connectivity_protocol,
                gateway_transport_protocol=version.gateway_transport_protocol,
                management_method=version.management_method,
                protocol_config=version.protocol_config,
                capabilities=version.capabilities,
                metadata_schema=version.metadata_schema,
            ),
            proposed_sensors=[sensor_to_response(s) for s in sensors],
            deployment_separated_fields=list(DEPLOYMENT_SEPARATED_FIELDS),
            mode=plan.mode,
            configuration_fingerprint=plan.configuration_fingerprint,
            can_apply=plan.can_apply,
            existing_assignment_id=plan.existing_assignment_id,
            existing_application_status=plan.existing_application_status,
            sensors_to_create=[s.model_dump() for s in plan.sensors_to_create],
            sensors_unchanged=[s.model_dump() for s in plan.sensors_unchanged],
            existing_custom_sensors=[s.model_dump() for s in plan.existing_custom_sensors],
            protocol_defaults=plan.protocol_defaults,
            capabilities_plan=[c.model_dump() for c in plan.capabilities_plan],
            configuration_diffs=[d.model_dump() for d in plan.configuration_diffs],
            missing_deployment_fields=plan.missing_deployment_fields,
            conflicts=[c.model_dump() for c in plan.conflicts],
        )

    def assign_template(
        self,
        device_id: str,
        payload: TemplateAssignmentCreate,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> TemplateAssignmentResponse:
        require_template_admin(scope)

        # TenantGuard enforces org/tenant isolation (returns 404 on unauthorized UUIDs).
        TenantGuard.device(self.db, device_id, scope)
        TenantGuard.device_template_version(
            self.db,
            payload.template_version_id,
            scope,
        )

        # Lock device row to serialize concurrent assignments on the same device.
        device = self._lock_device(device_id)
        version = self.version_repo.get_by_id(
            payload.template_version_id,
            for_update=True,
        )
        assert version is not None
        template = self.template_repo.get_by_id(version.template_id, for_update=True)
        assert template is not None
        gateway = self.db.get(Gateway, device.gateway_id)
        assert gateway is not None

        if gateway.project_id != template.project_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cross-project assignment is not allowed: device and template must belong to the same project.",
            )
        if template.status == TEMPLATE_STATUS_ARCHIVED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot assign a version from an archived template.",
            )
        if version.status != TEMPLATE_VERSION_STATUS_PUBLISHED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Only PUBLISHED template versions can be assigned "
                    f"(current version status: '{version.status}')."
                ),
            )

        dev_proto = (device.connectivity_protocol or "").upper()
        ver_proto = (version.connectivity_protocol or "").upper()
        if dev_proto != ver_proto:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"Incompatible equipment protocol: device uses '{dev_proto}', "
                    f"but template version uses '{ver_proto}'."
                ),
            )

        now = utcnow()
        try:
            previous = self.assignment_repo.get_active_for_device(
                device.id,
                for_update=True,
            )
            if previous is not None:
                previous.status = ASSIGNMENT_STATUS_SUPERSEDED
                previous.ended_at = now
                # Flush first so active_device_id generated column becomes NULL
                # before inserting the new ACTIVE row under the UNIQUE constraint.
                self.db.flush()
                record_template_audit(
                    self.db,
                    action=AUDIT_TEMPLATE_ASSIGNMENT_SUPERSEDED,
                    resource_type="device_template_assignment",
                    resource_id=previous.id,
                    user_id=actor_id,
                    user_name=actor_name,
                    ip_address=ip_address,
                    details={
                        "device_id": device.id,
                        "previous_template_version_id": previous.template_version_id,
                        "superseded_by_template_version_id": version.id,
                        "ended_at": now.isoformat().replace("+00:00", "Z"),
                    },
                )

            assignment = DeviceTemplateAssignment(
                device_id=device.id,
                template_version_id=version.id,
                assigned_by=actor_id,
                assigned_at=now,
                assignment_source=payload.assignment_source,
                status=ASSIGNMENT_STATUS_ACTIVE,
                ended_at=None,
                is_active=True,
            )
            self.assignment_repo.add(assignment)

            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_ASSIGNED,
                resource_type="device_template_assignment",
                resource_id=assignment.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={
                    "device_id": device.id,
                    "device_code": device.code,
                    "template_id": template.id,
                    "template_code": template.code,
                    "template_version_id": version.id,
                    "version_number": version.version_number,
                    "version_label": version.version_label,
                    "assignment_source": assignment.assignment_source,
                    "superseded_assignment_id": previous.id if previous else None,
                    "assignment_mode": "METADATA_ONLY",
                    "applied_to_runtime": False,
                },
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Concurrent template assignment conflict; only one ACTIVE assignment is allowed per device.",
            ) from exc

        reloaded = self.assignment_repo.get_by_id(assignment.id)
        assert reloaded is not None
        return assignment_to_response(reloaded)

    def get_current_assignment(
        self,
        device_id: str,
        scope: AccessScope,
    ) -> TemplateAssignmentResponse | None:
        require_template_read(scope)
        TenantGuard.device(self.db, device_id, scope)
        active = self.assignment_repo.get_active_for_device(device_id)
        return assignment_to_response(active) if active is not None else None

    def get_assignment_history(
        self,
        device_id: str,
        scope: AccessScope,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> TemplateAssignmentHistoryResponse:
        require_template_read(scope)
        TenantGuard.device(self.db, device_id, scope)
        items, total = self.assignment_repo.list_history_for_device(
            device_id,
            page=page,
            page_size=page_size,
        )
        active = self.assignment_repo.get_active_for_device(device_id)
        return TemplateAssignmentHistoryResponse(
            device_id=device_id,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=ceil(total / page_size) if total else 1,
            active_assignment=(
                assignment_to_response(active) if active is not None else None
            ),
            items=[assignment_to_response(item) for item in items],
        )
