"""
app/modules/device_templates/services/sensor_service.py

Template sensor definition management service (Phase 5A.3.2-C).

All mutations strictly require a DRAFT parent version belonging to a non-archived
template. Published and deprecated sensor snapshots are immutable.
"""

from __future__ import annotations

import json

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope
from app.core.tenant_guard import TenantGuard
from app.modules.device_templates.constants import (
    AUDIT_TEMPLATE_SENSOR_CREATED,
    AUDIT_TEMPLATE_SENSOR_REMOVED,
    AUDIT_TEMPLATE_SENSOR_UPDATED,
    TEMPLATE_STATUS_ARCHIVED,
    TEMPLATE_VERSION_STATUS_DRAFT,
)
from app.modules.device_templates.models.device_template_sensor import (
    DeviceTemplateSensor,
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
    TemplateSensorCreate,
    TemplateSensorResponse,
    TemplateSensorUpdate,
)
from app.modules.device_templates.services.common import (
    record_template_audit,
    require_template_admin,
    require_template_read,
    sensor_to_response,
)
from app.modules.device_templates.validators.protocol import (
    validate_register_overlaps,
    validate_sensor_definition,
)


def _assert_draft_parent(version, template) -> None:
    if template.status == TEMPLATE_STATUS_ARCHIVED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot modify sensors on an archived template.",
        )
    if version.status != TEMPLATE_VERSION_STATUS_DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Sensors can only be modified on DRAFT template versions "
                f"(current version status: '{version.status}')."
            ),
        )


class DeviceTemplateSensorService:
    def __init__(self, db: Session):
        self.db = db
        self.template_repo = DeviceTemplateRepository(db)
        self.version_repo = DeviceTemplateVersionRepository(db)
        self.sensor_repo = DeviceTemplateSensorRepository(db)

    def add_sensor(
        self,
        version_id: str,
        payload: TemplateSensorCreate,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> TemplateSensorResponse:
        require_template_admin(scope)
        TenantGuard.device_template_version(self.db, version_id, scope)

        version = self.version_repo.get_by_id(version_id, for_update=True)
        assert version is not None
        template = self.template_repo.get_by_id(version.template_id, for_update=True)
        assert template is not None
        _assert_draft_parent(version, template)

        if self.sensor_repo.exists_by_version_and_code(version.id, payload.code):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Sensor code '{payload.code}' already exists in this template version.",
            )

        try:
            validated_rm = validate_sensor_definition(
                data_type=payload.data_type,
                min_value=payload.min_value,
                max_value=payload.max_value,
                default_value=payload.default_value,
                sampling_interval=payload.sampling_interval,
                calibration_scale=payload.calibration_scale,
                calibration_offset=payload.calibration_offset,
                display_order=payload.display_order,
                register_mapping=payload.register_mapping,
                version_protocol=version.connectivity_protocol,
            )
            existing = self.sensor_repo.list_by_version(version.id)
            entries = [(s.code, s.register_mapping) for s in existing]
            entries.append((payload.code, validated_rm))
            validate_register_overlaps(entries)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

        sensor = DeviceTemplateSensor(
            template_version_id=version.id,
            code=payload.code,
            name=payload.name,
            sensor_type=payload.sensor_type,
            unit=payload.unit,
            data_type=payload.data_type,
            min_value=payload.min_value,
            max_value=payload.max_value,
            default_value=payload.default_value,
            sampling_interval=payload.sampling_interval,
            calibration_scale=payload.calibration_scale,
            calibration_offset=payload.calibration_offset,
            register_mapping_json=(
                json.dumps(validated_rm) if validated_rm is not None else None
            ),
            is_required=payload.is_required,
            display_order=payload.display_order,
            is_active=True,
        )
        try:
            self.sensor_repo.add(sensor)

            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_SENSOR_CREATED,
                resource_type="device_template_sensor",
                resource_id=sensor.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={
                    "template_id": template.id,
                    "template_version_id": version.id,
                    "code": sensor.code,
                    "sensor_type": sensor.sensor_type,
                    "data_type": sensor.data_type,
                },
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Sensor code '{payload.code}' already exists in this template version.",
            ) from exc

        self.db.refresh(sensor)
        return sensor_to_response(sensor)

    def list_sensors(
        self,
        version_id: str,
        scope: AccessScope,
    ) -> list[TemplateSensorResponse]:
        require_template_read(scope)
        TenantGuard.device_template_version(self.db, version_id, scope)
        sensors = self.sensor_repo.list_by_version(version_id)
        return [sensor_to_response(s) for s in sensors]

    def update_sensor(
        self,
        sensor_id: str,
        payload: TemplateSensorUpdate,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> TemplateSensorResponse:
        require_template_admin(scope)
        sensor = TenantGuard.device_template_sensor(self.db, sensor_id, scope)

        version = self.version_repo.get_by_id(sensor.template_version_id, for_update=True)
        assert version is not None
        template = self.template_repo.get_by_id(version.template_id, for_update=True)
        assert template is not None
        _assert_draft_parent(version, template)

        provided = payload.model_fields_set
        if not provided:
            return sensor_to_response(sensor)

        new_code = payload.code if "code" in provided and payload.code is not None else sensor.code
        if new_code != sensor.code:
            if self.sensor_repo.exists_by_version_and_code(
                version.id,
                new_code,
                exclude_id=sensor.id,
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Sensor code '{new_code}' already exists in this template version.",
                )

        merged_data_type = (
            payload.data_type
            if "data_type" in provided and payload.data_type is not None
            else sensor.data_type
        )
        merged_min = payload.min_value if "min_value" in provided else sensor.min_value
        merged_max = payload.max_value if "max_value" in provided else sensor.max_value
        merged_default = (
            payload.default_value if "default_value" in provided else sensor.default_value
        )
        merged_interval = (
            payload.sampling_interval
            if "sampling_interval" in provided
            else sensor.sampling_interval
        )
        merged_scale = (
            payload.calibration_scale
            if "calibration_scale" in provided and payload.calibration_scale is not None
            else sensor.calibration_scale
        )
        merged_offset = (
            payload.calibration_offset
            if "calibration_offset" in provided and payload.calibration_offset is not None
            else sensor.calibration_offset
        )
        merged_order = (
            payload.display_order
            if "display_order" in provided and payload.display_order is not None
            else sensor.display_order
        )
        merged_mapping = (
            payload.register_mapping
            if "register_mapping" in provided
            else sensor.register_mapping
        )

        try:
            validated_rm = validate_sensor_definition(
                data_type=merged_data_type,
                min_value=merged_min,
                max_value=merged_max,
                default_value=merged_default,
                sampling_interval=merged_interval,
                calibration_scale=merged_scale,
                calibration_offset=merged_offset,
                display_order=merged_order,
                register_mapping=merged_mapping,
                version_protocol=version.connectivity_protocol,
            )
            others = [
                s for s in self.sensor_repo.list_by_version(version.id) if s.id != sensor.id
            ]
            entries = [(s.code, s.register_mapping) for s in others]
            entries.append((new_code, validated_rm))
            validate_register_overlaps(entries)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

        sensor.code = new_code
        if "name" in provided and payload.name is not None:
            sensor.name = payload.name
        if "sensor_type" in provided and payload.sensor_type is not None:
            sensor.sensor_type = payload.sensor_type
        if "unit" in provided:
            sensor.unit = payload.unit
        sensor.data_type = merged_data_type
        sensor.min_value = merged_min
        sensor.max_value = merged_max
        sensor.default_value = merged_default
        sensor.sampling_interval = merged_interval
        sensor.calibration_scale = merged_scale
        sensor.calibration_offset = merged_offset
        sensor.display_order = merged_order
        sensor.register_mapping_json = (
            json.dumps(validated_rm) if validated_rm is not None else None
        )
        if "is_required" in provided and payload.is_required is not None:
            sensor.is_required = payload.is_required

        record_template_audit(
            self.db,
            action=AUDIT_TEMPLATE_SENSOR_UPDATED,
            resource_type="device_template_sensor",
            resource_id=sensor.id,
            user_id=actor_id,
            user_name=actor_name,
            ip_address=ip_address,
            details={
                "template_id": template.id,
                "template_version_id": version.id,
                "code": sensor.code,
                "updated_fields": sorted(provided),
            },
        )

        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Sensor code '{new_code}' already exists in this template version.",
            ) from exc

        self.db.refresh(sensor)
        return sensor_to_response(sensor)

    def remove_sensor(
        self,
        sensor_id: str,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> None:
        require_template_admin(scope)
        sensor = TenantGuard.device_template_sensor(self.db, sensor_id, scope)

        version = self.version_repo.get_by_id(sensor.template_version_id, for_update=True)
        assert version is not None
        template = self.template_repo.get_by_id(version.template_id, for_update=True)
        assert template is not None
        _assert_draft_parent(version, template)

        code = sensor.code
        version_id = version.id
        template_id = template.id

        self.sensor_repo.delete(sensor)

        record_template_audit(
            self.db,
            action=AUDIT_TEMPLATE_SENSOR_REMOVED,
            resource_type="device_template_sensor",
            resource_id=sensor_id,
            user_id=actor_id,
            user_name=actor_name,
            ip_address=ip_address,
            details={
                "template_id": template_id,
                "template_version_id": version_id,
                "code": code,
            },
        )
        self.db.commit()
