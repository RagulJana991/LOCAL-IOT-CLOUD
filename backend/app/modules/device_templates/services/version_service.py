"""
app/modules/device_templates/services/version_service.py

Version lifecycle management service (Phase 5A.3.2-C).

Enforces:
    DRAFT -> PUBLISHED -> DEPRECATED
    - Only DRAFT versions may be edited.
    - PUBLISHED and DEPRECATED snapshots and their sensors are immutable.
    - Publishing never automatically modifies existing device assignments.
"""

from __future__ import annotations

import json

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope
from app.core.tenant_guard import TenantGuard
from app.modules.device_templates.constants import (
    AUDIT_TEMPLATE_VERSION_CREATED,
    AUDIT_TEMPLATE_VERSION_DEPRECATED,
    AUDIT_TEMPLATE_VERSION_PUBLISHED,
    TEMPLATE_STATUS_ARCHIVED,
    TEMPLATE_VERSION_STATUS_DEPRECATED,
    TEMPLATE_VERSION_STATUS_DRAFT,
    TEMPLATE_VERSION_STATUS_PUBLISHED,
)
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
    FieldDiff,
    SensorDiffEntry,
    TemplateVersionCompareResponse,
    TemplateVersionCreate,
    TemplateVersionDeprecateRequest,
    TemplateVersionPublishRequest,
    TemplateVersionResponse,
    TemplateVersionSummary,
    TemplateVersionUpdate,
)
from app.modules.device_templates.services.common import (
    record_template_audit,
    require_template_admin,
    require_template_read,
    utcnow,
    version_to_response,
    version_to_summary,
)
from app.modules.device_templates.validators.protocol import (
    validate_capabilities,
    validate_register_overlaps,
    validate_sensor_definition,
    validate_template_protocol_config,
)
from app.modules.device_templates.validators.security import validate_metadata_schema

_COMPARE_VERSION_FIELDS: tuple[str, ...] = (
    "connectivity_protocol",
    "gateway_transport_protocol",
    "management_method",
    "protocol_config",
    "capabilities",
    "metadata_schema",
    "change_notes",
)

_COMPARE_SENSOR_FIELDS: tuple[str, ...] = (
    "name",
    "sensor_type",
    "unit",
    "data_type",
    "min_value",
    "max_value",
    "default_value",
    "sampling_interval",
    "calibration_scale",
    "calibration_offset",
    "register_mapping",
    "is_required",
    "display_order",
)


def _sensor_snapshot_dict(sensor: DeviceTemplateSensor) -> dict:
    return {
        "code": sensor.code,
        "name": sensor.name,
        "sensor_type": sensor.sensor_type,
        "unit": sensor.unit,
        "data_type": sensor.data_type,
        "min_value": sensor.min_value,
        "max_value": sensor.max_value,
        "default_value": sensor.default_value,
        "sampling_interval": sensor.sampling_interval,
        "calibration_scale": sensor.calibration_scale,
        "calibration_offset": sensor.calibration_offset,
        "register_mapping": sensor.register_mapping,
        "is_required": bool(sensor.is_required),
        "display_order": sensor.display_order,
    }


def _raise_validation_422(exc: ValueError) -> None:
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=str(exc),
    ) from exc


class DeviceTemplateVersionService:
    def __init__(self, db: Session):
        self.db = db
        self.template_repo = DeviceTemplateRepository(db)
        self.version_repo = DeviceTemplateVersionRepository(db)
        self.sensor_repo = DeviceTemplateSensorRepository(db)

    def create_version(
        self,
        template_id: str,
        payload: TemplateVersionCreate,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> TemplateVersionResponse:
        require_template_admin(scope)
        TenantGuard.device_template(self.db, template_id, scope)

        # Lock parent template row to serialize concurrent version number allocation.
        template = self.template_repo.get_by_id(template_id, for_update=True)
        assert template is not None

        if template.status == TEMPLATE_STATUS_ARCHIVED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot create a new version on an archived template.",
            )

        if self.version_repo.get_by_template_and_label(template.id, payload.version_label):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Version label '{payload.version_label}' already exists for this template.",
            )

        source_version: DeviceTemplateVersion | None = None
        if payload.clone_from_version_id:
            source_version = self.version_repo.get_by_id(
                payload.clone_from_version_id,
                include_sensors=True,
            )
            if source_version is None or source_version.template_id != template.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="clone_from_version_id must belong to this template.",
                )

        # Merge inherited values from clone source with explicit request fields.
        provided = payload.model_fields_set
        connectivity_protocol = (
            payload.connectivity_protocol
            if "connectivity_protocol" in provided and payload.connectivity_protocol is not None
            else (source_version.connectivity_protocol if source_version else "MODBUS_TCP")
        )
        gateway_transport_protocol = (
            payload.gateway_transport_protocol
            if "gateway_transport_protocol" in provided
            else (source_version.gateway_transport_protocol if source_version else None)
        )
        management_method = (
            payload.management_method
            if "management_method" in provided and payload.management_method is not None
            else (source_version.management_method if source_version else "MANUAL")
        )
        raw_protocol_config = (
            payload.protocol_config
            if "protocol_config" in provided
            else (source_version.protocol_config if source_version else None)
        )
        raw_capabilities = (
            payload.capabilities
            if "capabilities" in provided
            else (source_version.capabilities if source_version else [])
        )
        raw_metadata_schema = (
            payload.metadata_schema
            if "metadata_schema" in provided
            else (source_version.metadata_schema if source_version else None)
        )

        try:
            validated_cfg = validate_template_protocol_config(
                connectivity_protocol,
                gateway_transport_protocol,
                raw_protocol_config,
            )
            validated_caps = validate_capabilities(raw_capabilities)
            validated_meta = validate_metadata_schema(raw_metadata_schema)
        except ValueError as exc:
            _raise_validation_422(exc)

        next_number = self.version_repo.get_next_version_number(template.id)
        version = DeviceTemplateVersion(
            template_id=template.id,
            version_number=next_number,
            version_label=payload.version_label,
            connectivity_protocol=connectivity_protocol,
            gateway_transport_protocol=gateway_transport_protocol,
            management_method=management_method,
            protocol_config_json=(
                json.dumps(validated_cfg) if validated_cfg is not None else None
            ),
            capabilities_json=json.dumps(validated_caps),
            metadata_schema_json=(
                json.dumps(validated_meta) if validated_meta is not None else None
            ),
            status=TEMPLATE_VERSION_STATUS_DRAFT,
            published_at=None,
            published_by=None,
            change_notes=payload.change_notes,
            is_active=True,
        )
        try:
            self.version_repo.add(version)

            cloned_sensor_count = 0
            if source_version is not None and payload.clone_sensors:
                source_sensors = self.sensor_repo.list_by_version(source_version.id)
                for s in source_sensors:
                    if s.register_mapping is not None:
                        try:
                            validate_sensor_definition(
                                data_type=s.data_type,
                                min_value=s.min_value,
                                max_value=s.max_value,
                                default_value=s.default_value,
                                sampling_interval=s.sampling_interval,
                                calibration_scale=s.calibration_scale,
                                calibration_offset=s.calibration_offset,
                                display_order=s.display_order,
                                register_mapping=s.register_mapping,
                                version_protocol=connectivity_protocol,
                            )
                        except ValueError as exc:
                            self.db.rollback()
                            _raise_validation_422(exc)
                    self.sensor_repo.add(
                        DeviceTemplateSensor(
                            template_version_id=version.id,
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
                    cloned_sensor_count += 1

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
                    "cloned_from_version_id": source_version.id if source_version else None,
                    "cloned_sensor_count": cloned_sensor_count,
                },
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Concurrent version creation conflict or duplicate version label; please retry.",
            ) from exc

        reloaded = self.version_repo.get_by_id(version.id, include_sensors=True)
        assert reloaded is not None
        return version_to_response(reloaded)

    def list_versions(
        self,
        template_id: str,
        scope: AccessScope,
        *,
        status_filter: str | None = None,
    ) -> list[TemplateVersionSummary]:
        require_template_read(scope)
        TenantGuard.device_template(self.db, template_id, scope)
        versions = self.version_repo.list_by_template(
            template_id,
            status=status_filter,
            include_sensors=True,
        )
        return [version_to_summary(v) for v in versions]

    def get_version(
        self,
        version_id: str,
        scope: AccessScope,
    ) -> TemplateVersionResponse:
        require_template_read(scope)
        TenantGuard.device_template_version(self.db, version_id, scope)
        version = self.version_repo.get_by_id(version_id, include_sensors=True)
        assert version is not None
        return version_to_response(version)

    def update_version(
        self,
        version_id: str,
        payload: TemplateVersionUpdate,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> TemplateVersionResponse:
        require_template_admin(scope)
        TenantGuard.device_template_version(self.db, version_id, scope)

        version = self.version_repo.get_by_id(
            version_id,
            for_update=True,
            include_sensors=True,
        )
        assert version is not None
        template = self.template_repo.get_by_id(version.template_id, for_update=True)
        assert template is not None

        if template.status == TEMPLATE_STATUS_ARCHIVED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot modify a version belonging to an archived template.",
            )
        if version.status != TEMPLATE_VERSION_STATUS_DRAFT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Version status is '{version.status}'. Only DRAFT versions may be modified; "
                    "create a new DRAFT version instead."
                ),
            )

        provided = payload.model_fields_set
        if not provided:
            return version_to_response(version)

        if "version_label" in provided and payload.version_label is not None:
            existing = self.version_repo.get_by_template_and_label(
                template.id,
                payload.version_label,
                exclude_id=version.id,
            )
            if existing is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Version label '{payload.version_label}' already exists for this template.",
                )
            version.version_label = payload.version_label

        connectivity_protocol = (
            payload.connectivity_protocol
            if "connectivity_protocol" in provided and payload.connectivity_protocol is not None
            else version.connectivity_protocol
        )
        gateway_transport_protocol = (
            payload.gateway_transport_protocol
            if "gateway_transport_protocol" in provided
            else version.gateway_transport_protocol
        )
        management_method = (
            payload.management_method
            if "management_method" in provided and payload.management_method is not None
            else version.management_method
        )
        raw_protocol_config = (
            payload.protocol_config
            if "protocol_config" in provided
            else version.protocol_config
        )
        raw_capabilities = (
            payload.capabilities
            if "capabilities" in provided
            else version.capabilities
        )
        raw_metadata_schema = (
            payload.metadata_schema
            if "metadata_schema" in provided
            else version.metadata_schema
        )

        try:
            validated_cfg = validate_template_protocol_config(
                connectivity_protocol,
                gateway_transport_protocol,
                raw_protocol_config,
            )
            validated_caps = validate_capabilities(raw_capabilities)
            validated_meta = validate_metadata_schema(raw_metadata_schema)
            # Re-verify existing sensors remain compatible if protocol changed.
            if connectivity_protocol != version.connectivity_protocol:
                for sensor in version.sensors or []:
                    validate_sensor_definition(
                        data_type=sensor.data_type,
                        min_value=sensor.min_value,
                        max_value=sensor.max_value,
                        default_value=sensor.default_value,
                        sampling_interval=sensor.sampling_interval,
                        calibration_scale=sensor.calibration_scale,
                        calibration_offset=sensor.calibration_offset,
                        display_order=sensor.display_order,
                        register_mapping=sensor.register_mapping,
                        version_protocol=connectivity_protocol,
                    )
        except ValueError as exc:
            _raise_validation_422(exc)

        version.connectivity_protocol = connectivity_protocol
        version.gateway_transport_protocol = gateway_transport_protocol
        version.management_method = management_method
        version.protocol_config_json = (
            json.dumps(validated_cfg) if validated_cfg is not None else None
        )
        version.capabilities_json = json.dumps(validated_caps)
        version.metadata_schema_json = (
            json.dumps(validated_meta) if validated_meta is not None else None
        )
        if "change_notes" in provided:
            version.change_notes = payload.change_notes

        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Version update conflicted with an existing version label.",
            ) from exc

        reloaded = self.version_repo.get_by_id(version.id, include_sensors=True)
        assert reloaded is not None
        return version_to_response(reloaded)

    def publish_version(
        self,
        version_id: str,
        payload: TemplateVersionPublishRequest | None,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> TemplateVersionResponse:
        require_template_admin(scope)
        TenantGuard.device_template_version(self.db, version_id, scope)

        version = self.version_repo.get_by_id(
            version_id,
            for_update=True,
            include_sensors=True,
        )
        assert version is not None
        template = self.template_repo.get_by_id(version.template_id, for_update=True)
        assert template is not None

        if template.status == TEMPLATE_STATUS_ARCHIVED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot publish a version belonging to an archived template.",
            )
        if version.status != TEMPLATE_VERSION_STATUS_DRAFT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Only DRAFT versions can be published (current status: '{version.status}').",
            )

        # Full validation before transitioning to immutable PUBLISHED snapshot.
        try:
            validate_template_protocol_config(
                version.connectivity_protocol,
                version.gateway_transport_protocol,
                version.protocol_config,
            )
            validate_capabilities(version.capabilities)
            validate_metadata_schema(version.metadata_schema)
            sensors = self.sensor_repo.list_by_version(version.id)
            mapping_entries: list[tuple[str, dict | None]] = []
            for s in sensors:
                validated_rm = validate_sensor_definition(
                    data_type=s.data_type,
                    min_value=s.min_value,
                    max_value=s.max_value,
                    default_value=s.default_value,
                    sampling_interval=s.sampling_interval,
                    calibration_scale=s.calibration_scale,
                    calibration_offset=s.calibration_offset,
                    display_order=s.display_order,
                    register_mapping=s.register_mapping,
                    version_protocol=version.connectivity_protocol,
                )
                mapping_entries.append((s.code, validated_rm))
            validate_register_overlaps(mapping_entries)
        except ValueError as exc:
            _raise_validation_422(exc)

        version.status = TEMPLATE_VERSION_STATUS_PUBLISHED
        version.published_at = utcnow()
        version.published_by = actor_id
        if payload and payload.change_notes is not None:
            version.change_notes = payload.change_notes

        # Note: Existing device assignments are intentionally NOT modified on publish.
        record_template_audit(
            self.db,
            action=AUDIT_TEMPLATE_VERSION_PUBLISHED,
            resource_type="device_template_version",
            resource_id=version.id,
            user_id=actor_id,
            user_name=actor_name,
            ip_address=ip_address,
            details={
                "template_id": template.id,
                "template_code": template.code,
                "version_number": version.version_number,
                "version_label": version.version_label,
                "sensor_count": len(sensors),
                "published_at": version.published_at.isoformat().replace("+00:00", "Z"),
            },
        )
        self.db.commit()

        reloaded = self.version_repo.get_by_id(version.id, include_sensors=True)
        assert reloaded is not None
        return version_to_response(reloaded)

    def deprecate_version(
        self,
        version_id: str,
        payload: TemplateVersionDeprecateRequest | None,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> TemplateVersionResponse:
        require_template_admin(scope)
        TenantGuard.device_template_version(self.db, version_id, scope)

        version = self.version_repo.get_by_id(
            version_id,
            for_update=True,
            include_sensors=True,
        )
        assert version is not None

        if version.status != TEMPLATE_VERSION_STATUS_PUBLISHED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Only PUBLISHED versions can be deprecated (current status: '{version.status}')."
                ),
            )

        version.status = TEMPLATE_VERSION_STATUS_DEPRECATED

        record_template_audit(
            self.db,
            action=AUDIT_TEMPLATE_VERSION_DEPRECATED,
            resource_type="device_template_version",
            resource_id=version.id,
            user_id=actor_id,
            user_name=actor_name,
            ip_address=ip_address,
            details={
                "template_id": version.template_id,
                "version_number": version.version_number,
                "version_label": version.version_label,
                "reason": payload.reason if payload else None,
            },
        )
        self.db.commit()

        reloaded = self.version_repo.get_by_id(version.id, include_sensors=True)
        assert reloaded is not None
        return version_to_response(reloaded)

    def compare_versions(
        self,
        source_version_id: str,
        target_version_id: str,
        scope: AccessScope,
    ) -> TemplateVersionCompareResponse:
        require_template_read(scope)
        TenantGuard.device_template_version(self.db, source_version_id, scope)
        TenantGuard.device_template_version(self.db, target_version_id, scope)

        source = self.version_repo.get_by_id(source_version_id, include_sensors=True)
        target = self.version_repo.get_by_id(target_version_id, include_sensors=True)
        assert source is not None and target is not None

        if source.template_id != target.template_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Both versions must belong to the same device template to compare.",
            )

        config_diffs: list[FieldDiff] = []
        for field_name in _COMPARE_VERSION_FIELDS:
            src_val = getattr(source, field_name)
            tgt_val = getattr(target, field_name)
            if src_val != tgt_val:
                config_diffs.append(
                    FieldDiff(field=field_name, from_value=src_val, to_value=tgt_val)
                )

        src_sensors = {s.code: _sensor_snapshot_dict(s) for s in (source.sensors or [])}
        tgt_sensors = {s.code: _sensor_snapshot_dict(s) for s in (target.sensors or [])}

        added: list[SensorDiffEntry] = []
        removed: list[SensorDiffEntry] = []
        modified: list[SensorDiffEntry] = []
        unchanged_count = 0

        for code in sorted(set(src_sensors.keys()) | set(tgt_sensors.keys())):
            in_src = code in src_sensors
            in_tgt = code in tgt_sensors
            if not in_src and in_tgt:
                added.append(
                    SensorDiffEntry(
                        code=code,
                        change_type="ADDED",
                        from_sensor=None,
                        to_sensor=tgt_sensors[code],
                    )
                )
            elif in_src and not in_tgt:
                removed.append(
                    SensorDiffEntry(
                        code=code,
                        change_type="REMOVED",
                        from_sensor=src_sensors[code],
                        to_sensor=None,
                    )
                )
            else:
                changed_fields: list[FieldDiff] = []
                for f in _COMPARE_SENSOR_FIELDS:
                    if src_sensors[code][f] != tgt_sensors[code][f]:
                        changed_fields.append(
                            FieldDiff(
                                field=f,
                                from_value=src_sensors[code][f],
                                to_value=tgt_sensors[code][f],
                            )
                        )
                if changed_fields:
                    modified.append(
                        SensorDiffEntry(
                            code=code,
                            change_type="MODIFIED",
                            from_sensor=src_sensors[code],
                            to_sensor=tgt_sensors[code],
                            changed_fields=changed_fields,
                        )
                    )
                else:
                    unchanged_count += 1

        return TemplateVersionCompareResponse(
            template_id=source.template_id,
            source_version=version_to_summary(source),
            target_version=version_to_summary(target),
            configuration_diffs=config_diffs,
            sensors_added=added,
            sensors_removed=removed,
            sensors_modified=modified,
            sensors_unchanged_count=unchanged_count,
        )
