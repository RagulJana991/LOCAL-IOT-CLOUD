"""
app/modules/device_templates/services/template_service.py

Template catalog management service (Phase 5A.3.2-C).
"""

from __future__ import annotations

import json
from math import ceil

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope
from app.core.tenant_guard import TenantGuard
from app.modules.device_templates.constants import (
    AUDIT_TEMPLATE_ARCHIVED,
    AUDIT_TEMPLATE_CREATED,
    AUDIT_TEMPLATE_DUPLICATED,
    AUDIT_TEMPLATE_UPDATED,
    AUDIT_TEMPLATE_VERSION_CREATED,
    TEMPLATE_STATUS_ACTIVE,
    TEMPLATE_STATUS_ARCHIVED,
    TEMPLATE_VERSION_STATUS_DRAFT,
)
from app.modules.device_templates.models.device_template import DeviceTemplate
from app.modules.device_templates.models.device_template_sensor import (
    DeviceTemplateSensor,
)
from app.modules.device_templates.models.device_template_version import (
    DeviceTemplateVersion,
)
from app.modules.device_templates.repositories.sensor_repository import (
    DeviceTemplateSensorRepository,
)
from app.modules.device_templates.repositories.template_repository import (
    DeviceTemplateRepository,
)
from app.modules.device_templates.repositories.version_repository import (
    DeviceTemplateVersionRepository,
)
from app.modules.device_templates.schemas.template import (
    DeviceTemplateArchiveRequest,
    DeviceTemplateCreate,
    DeviceTemplateDetail,
    DeviceTemplateDuplicateRequest,
    DeviceTemplateListResponse,
    DeviceTemplateUpdate,
)
from app.modules.device_templates.services.common import (
    record_template_audit,
    require_template_admin,
    require_template_read,
    template_to_detail,
    template_to_summary,
)


class DeviceTemplateService:
    def __init__(self, db: Session):
        self.db = db
        self.template_repo = DeviceTemplateRepository(db)
        self.version_repo = DeviceTemplateVersionRepository(db)
        self.sensor_repo = DeviceTemplateSensorRepository(db)

    def _sensor_counts_for_template(self, template: DeviceTemplate) -> dict[str, int]:
        version_ids = [v.id for v in (template.versions or [])]
        if not version_ids:
            return {}
        rows = self.db.execute(
            select(
                DeviceTemplateSensor.template_version_id,
                func.count(DeviceTemplateSensor.id),
            )
            .where(DeviceTemplateSensor.template_version_id.in_(version_ids))
            .group_by(DeviceTemplateSensor.template_version_id)
        ).all()
        return {vid: int(cnt) for vid, cnt in rows}

    def create_template(
        self,
        payload: DeviceTemplateCreate,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> DeviceTemplateDetail:
        require_template_admin(scope)
        project = TenantGuard.project(self.db, payload.project_id, scope)

        if self.template_repo.exists_by_project_and_code(project.id, payload.code):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Template code '{payload.code}' already exists in this project.",
            )

        template = DeviceTemplate(
            project_id=project.id,
            code=payload.code,
            name=payload.name,
            description=payload.description,
            device_category=payload.device_category,
            manufacturer=payload.manufacturer,
            model=payload.model,
            status=TEMPLATE_STATUS_ACTIVE,
            created_by=actor_id,
            is_active=True,
        )
        try:
            self.template_repo.add(template)

            # Automatically create initial DRAFT version (v1).
            if payload.initial_version is not None:
                init = payload.initial_version
                version = DeviceTemplateVersion(
                    template_id=template.id,
                    version_number=1,
                    version_label=init.version_label,
                    connectivity_protocol=init.connectivity_protocol,
                    gateway_transport_protocol=init.gateway_transport_protocol,
                    management_method=init.management_method,
                    protocol_config_json=(
                        json.dumps(init.protocol_config)
                        if init.protocol_config is not None
                        else None
                    ),
                    capabilities_json=json.dumps(init.capabilities),
                    metadata_schema_json=(
                        json.dumps(init.metadata_schema)
                        if init.metadata_schema is not None
                        else None
                    ),
                    status=TEMPLATE_VERSION_STATUS_DRAFT,
                    change_notes=init.change_notes,
                    is_active=True,
                )
            else:
                is_industrial = payload.device_category == "INDUSTRIAL"
                version = DeviceTemplateVersion(
                    template_id=template.id,
                    version_number=1,
                    version_label="1.0.0",
                    connectivity_protocol="MODBUS_TCP" if is_industrial else "MQTT",
                    gateway_transport_protocol="MQTT" if is_industrial else None,
                    management_method="GATEWAY_MANAGED" if is_industrial else "MANUAL",
                    protocol_config_json=None,
                    capabilities_json=json.dumps([]),
                    metadata_schema_json=None,
                    status=TEMPLATE_VERSION_STATUS_DRAFT,
                    change_notes="Initial draft version.",
                    is_active=True,
                )

            self.version_repo.add(version)

            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_CREATED,
                resource_type="device_template",
                resource_id=template.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={
                    "project_id": project.id,
                    "code": template.code,
                    "name": template.name,
                    "device_category": template.device_category,
                    "initial_version_id": version.id,
                    "initial_version_label": version.version_label,
                },
            )
            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_VERSION_CREATED,
                resource_type="device_template_version",
                resource_id=version.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={
                    "template_id": template.id,
                    "version_number": version.version_number,
                    "version_label": version.version_label,
                    "connectivity_protocol": version.connectivity_protocol,
                    "source": "initial_template_creation",
                },
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Template code '{payload.code}' already exists in this project.",
            ) from exc

        reloaded = self.template_repo.get_by_id(template.id, include_versions=True)
        assert reloaded is not None
        return template_to_detail(reloaded, sensor_counts={version.id: 0})

    def get_template(
        self,
        template_id: str,
        scope: AccessScope,
    ) -> DeviceTemplateDetail:
        require_template_read(scope)
        TenantGuard.device_template(self.db, template_id, scope)
        template = self.template_repo.get_by_id(template_id, include_versions=True)
        assert template is not None
        counts = self._sensor_counts_for_template(template)
        return template_to_detail(template, sensor_counts=counts)

    def list_templates(
        self,
        scope: AccessScope,
        *,
        project_id: str | None = None,
        search: str | None = None,
        status_filter: str | None = None,
        device_category: str | None = None,
        protocol: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> DeviceTemplateListResponse:
        require_template_read(scope)
        if project_id:
            TenantGuard.project(self.db, project_id, scope)

        items, total = self.template_repo.list_for_scope(
            scope,
            project_id=project_id,
            search=search,
            status=status_filter,
            device_category=device_category,
            protocol=protocol,
            page=page,
            page_size=page_size,
        )
        return DeviceTemplateListResponse(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=ceil(total / page_size) if total else 1,
            items=[template_to_summary(t) for t in items],
        )

    def update_template(
        self,
        template_id: str,
        payload: DeviceTemplateUpdate,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> DeviceTemplateDetail:
        require_template_admin(scope)
        TenantGuard.device_template(self.db, template_id, scope)
        template = self.template_repo.get_by_id(
            template_id,
            for_update=True,
            include_versions=True,
        )
        assert template is not None

        if template.status == TEMPLATE_STATUS_ARCHIVED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Archived templates cannot be modified.",
            )

        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            return template_to_detail(
                template,
                sensor_counts=self._sensor_counts_for_template(template),
            )

        changed: dict[str, dict[str, str | None]] = {}
        for field_name, new_value in updates.items():
            old_value = getattr(template, field_name)
            if old_value != new_value:
                changed[field_name] = {"from": old_value, "to": new_value}
                setattr(template, field_name, new_value)

        if changed:
            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_UPDATED,
                resource_type="device_template",
                resource_id=template.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={"project_id": template.project_id, "code": template.code, "changes": changed},
            )
            self.db.commit()

        reloaded = self.template_repo.get_by_id(template.id, include_versions=True)
        assert reloaded is not None
        return template_to_detail(
            reloaded,
            sensor_counts=self._sensor_counts_for_template(reloaded),
        )

    def duplicate_template(
        self,
        template_id: str,
        payload: DeviceTemplateDuplicateRequest,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> DeviceTemplateDetail:
        require_template_admin(scope)
        source = TenantGuard.device_template(self.db, template_id, scope)

        target_project_id = payload.target_project_id or source.project_id
        target_project = TenantGuard.project(self.db, target_project_id, scope)

        if self.template_repo.exists_by_project_and_code(target_project.id, payload.code):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Template code '{payload.code}' already exists in the target project.",
            )

        if payload.source_version_id:
            source_version = TenantGuard.device_template_version(
                self.db,
                payload.source_version_id,
                scope,
            )
            if source_version.template_id != source.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="source_version_id does not belong to the specified template.",
                )
        else:
            source_version = self.version_repo.get_latest_for_template(
                source.id,
                include_sensors=True,
            )

        new_template = DeviceTemplate(
            project_id=target_project.id,
            code=payload.code,
            name=payload.name,
            description=payload.description if payload.description is not None else source.description,
            device_category=source.device_category,
            manufacturer=source.manufacturer,
            model=source.model,
            status=TEMPLATE_STATUS_ACTIVE,
            created_by=actor_id,
            is_active=True,
        )
        try:
            self.template_repo.add(new_template)

            # Clone into an independent v1 DRAFT snapshot.
            new_version = DeviceTemplateVersion(
                template_id=new_template.id,
                version_number=1,
                version_label=payload.version_label,
                connectivity_protocol=(
                    source_version.connectivity_protocol if source_version else "MQTT"
                ),
                gateway_transport_protocol=(
                    source_version.gateway_transport_protocol if source_version else None
                ),
                management_method=(
                    source_version.management_method if source_version else "MANUAL"
                ),
                protocol_config_json=(
                    source_version.protocol_config_json if source_version else None
                ),
                capabilities_json=(
                    source_version.capabilities_json if source_version else json.dumps([])
                ),
                metadata_schema_json=(
                    source_version.metadata_schema_json if source_version else None
                ),
                status=TEMPLATE_VERSION_STATUS_DRAFT,
                published_at=None,
                published_by=None,
                change_notes=(
                    f"Duplicated from template '{source.code}' "
                    f"version '{source_version.version_label}'."
                    if source_version
                    else f"Duplicated from template '{source.code}'."
                ),
                is_active=True,
            )
            self.version_repo.add(new_version)

            cloned_sensors = 0
            if source_version is not None:
                source_sensors = self.sensor_repo.list_by_version(source_version.id)
                for s in source_sensors:
                    self.sensor_repo.add(
                        DeviceTemplateSensor(
                            template_version_id=new_version.id,
                            code=s.code,
                            name=s.name,
                            sensor_type=s.sensor_type,
                            unit=s.unit,
                            data_type=s.data_type,
                            min_value=s.min_value,
                            max_value=s.max_value,
                            default_value=s.default_value,
                            sampling_interval=s.sampling_interval,
                            calibration_scale=s.calibration_scale,
                            calibration_offset=s.calibration_offset,
                            register_mapping_json=s.register_mapping_json,
                            is_required=s.is_required,
                            display_order=s.display_order,
                            is_active=True,
                        )
                    )
                    cloned_sensors += 1

            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_DUPLICATED,
                resource_type="device_template",
                resource_id=new_template.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={
                    "source_template_id": source.id,
                    "source_template_code": source.code,
                    "source_version_id": source_version.id if source_version else None,
                    "target_project_id": target_project.id,
                    "new_code": new_template.code,
                    "new_version_id": new_version.id,
                    "cloned_sensors": cloned_sensors,
                },
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Template code '{payload.code}' already exists in the target project.",
            ) from exc

        reloaded = self.template_repo.get_by_id(new_template.id, include_versions=True)
        assert reloaded is not None
        return template_to_detail(reloaded, sensor_counts={new_version.id: cloned_sensors})

    def archive_template(
        self,
        template_id: str,
        payload: DeviceTemplateArchiveRequest | None,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> DeviceTemplateDetail:
        require_template_admin(scope)
        TenantGuard.device_template(self.db, template_id, scope)
        template = self.template_repo.get_by_id(
            template_id,
            for_update=True,
            include_versions=True,
        )
        assert template is not None

        if template.status == TEMPLATE_STATUS_ARCHIVED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Template is already archived.",
            )

        previous_status = template.status
        # Preserves all versions, sensors, existing devices, historical assignments, and telemetry.
        template.status = TEMPLATE_STATUS_ARCHIVED

        record_template_audit(
            self.db,
            action=AUDIT_TEMPLATE_ARCHIVED,
            resource_type="device_template",
            resource_id=template.id,
            user_id=actor_id,
            user_name=actor_name,
            ip_address=ip_address,
            details={
                "project_id": template.project_id,
                "code": template.code,
                "previous_status": previous_status,
                "reason": payload.reason if payload else None,
            },
        )
        self.db.commit()

        reloaded = self.template_repo.get_by_id(template.id, include_versions=True)
        assert reloaded is not None
        return template_to_detail(
            reloaded,
            sensor_counts=self._sensor_counts_for_template(reloaded),
        )
