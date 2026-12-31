"""
app/modules/device_templates/services/upgrade_engine.py

Template version comparison, upgrade preview/apply, immutable configuration
snapshots, and controlled rollback engine (Phase 5A.3.2-F).

Core safety guarantees:
  - Read-only update checks and previews (mutated=False, zero DB writes).
  - Secret-free configuration snapshots captured before upgrades and rollbacks.
  - Device-specific connection settings (host, port, unit_id, serial_port,
    endpoint_url) and credentials are always preserved.
  - Manual/custom sensors and historical telemetry (including last_reading_at)
    are never deleted or overwritten.
  - Sensors removed by an upgrade or introduced before a rollback are safely
    deactivated (is_active=False, status='INACTIVE') instead of deleted.
  - Re-upgrading after a rollback reactivates existing sensor rows (preserving
    sensor UUIDs and historical telemetry links).
  - Single atomic DB transaction with row locking, deterministic SHA-256
    fingerprint stale-preview protection, idempotent replay, and full audit trail.
  - No PC2 runtime synchronization, credential issuance, or device activation.
"""

from __future__ import annotations

import hashlib
import json
from math import ceil
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope
from app.core.tenant_guard import TenantGuard
from app.modules.device_templates.constants import (
    APPLICATION_STATUS_APPLIED,
    ASSIGNMENT_SOURCE_ROLLBACK,
    ASSIGNMENT_SOURCE_UPGRADE,
    ASSIGNMENT_STATUS_ACTIVE,
    ASSIGNMENT_STATUS_SUPERSEDED,
    AUDIT_DEVICE_SENSOR_UPDATED_BY_TEMPLATE,
    AUDIT_TEMPLATE_ASSIGNMENT_SUPERSEDED,
    AUDIT_TEMPLATE_CAPABILITIES_APPLIED,
    AUDIT_TEMPLATE_PROTOCOL_DEFAULTS_APPLIED,
    AUDIT_TEMPLATE_ROLLBACK_APPLIED,
    AUDIT_TEMPLATE_SENSORS_INSTANTIATED,
    AUDIT_TEMPLATE_SENSOR_DEACTIVATED,
    AUDIT_TEMPLATE_SENSOR_REACTIVATED,
    AUDIT_TEMPLATE_SNAPSHOT_CREATED,
    AUDIT_TEMPLATE_UPGRADE_APPLIED,
    CHANGE_BLOCKED,
    CHANGE_CONFLICT,
    CHANGE_CREATE,
    CHANGE_PRESERVE,
    CHANGE_UNCHANGED,
    SENSOR_SOURCE_TEMPLATE,
    SNAPSHOT_TYPE_PRE_ROLLBACK,
    SNAPSHOT_TYPE_PRE_UPGRADE,
    TEMPLATE_STATUS_ARCHIVED,
    TEMPLATE_VERSION_STATUS_PUBLISHED,
    UPGRADE_CHANGE_ADDED,
    UPGRADE_CHANGE_CONFLICT,
    UPGRADE_CHANGE_CUSTOM,
    UPGRADE_CHANGE_MODIFIED,
    UPGRADE_CHANGE_REMOVED,
    UPGRADE_CHANGE_UNCHANGED,
)
from app.modules.device_templates.models.device_template import DeviceTemplate
from app.modules.device_templates.models.device_template_assignment import (
    DeviceTemplateAssignment,
)
from app.modules.device_templates.models.device_template_sensor import (
    DeviceTemplateSensor,
)
from app.modules.device_templates.models.device_template_snapshot import (
    DeviceTemplateSnapshot,
)
from app.modules.device_templates.models.device_template_version import (
    DeviceTemplateVersion,
)
from app.modules.device_templates.repositories.assignment_repository import (
    DeviceTemplateAssignmentRepository,
)
from app.modules.device_templates.repositories.sensor_repository import (
    DeviceTemplateSensorRepository,
)
from app.modules.device_templates.repositories.snapshot_repository import (
    DeviceTemplateSnapshotRepository,
)
from app.modules.device_templates.repositories.template_repository import (
    DeviceTemplateRepository,
    _apply_for_update,
)
from app.modules.device_templates.repositories.version_repository import (
    DeviceTemplateVersionRepository,
)
from app.modules.device_templates.schemas.inheritance import (
    CapabilityPlanEntry,
    ConfigurationDiffEntry,
    DeploymentConfigInput,
    InheritanceConflict,
)
from app.modules.device_templates.schemas.upgrade import (
    AvailableTemplateVersion,
    DeviceTemplateUpdatesResponse,
    RollbackSensorPlanEntry,
    SensorFieldChange,
    TemplateRollbackApplyRequest,
    TemplateRollbackPreviewRequest,
    TemplateRollbackPreviewResponse,
    TemplateRollbackResultResponse,
    TemplateRollbackSummary,
    TemplateSnapshotListResponse,
    TemplateSnapshotSummary,
    TemplateUpgradeApplyRequest,
    TemplateUpgradePreviewRequest,
    TemplateUpgradePreviewResponse,
    TemplateUpgradeResultResponse,
    TemplateUpgradeSummary,
    UpgradeOverviewMetrics,
    UpgradeSensorPlanEntry,
)
from app.modules.device_templates.services.common import (
    record_template_audit,
    require_template_admin,
    require_template_read,
    utcnow,
)
from app.modules.device_templates.validators.protocol import (
    validate_modbus_register_mapping,
    validate_register_overlaps,
)
from app.modules.device_templates.validators.security import sanitize_audit_details
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_capability import DeviceCapability
from app.modules.devices.models.device_credential import DeviceCredential
from app.modules.devices.models.device_protocol_config import DeviceProtocolConfig
from app.modules.devices.schemas.protocol_config import sanitize_protocol_config_dict
from app.modules.gateways.models.gateway import Gateway
from app.modules.sensors.models.sensor import Sensor

_MODBUS_PROTOCOLS: frozenset[str] = frozenset({"MODBUS_TCP", "MODBUS_RTU"})
_PRIVILEGED_CAPABILITIES: frozenset[str] = frozenset(
    {"REMOTE_COMMANDS", "FACTORY_RESET", "RELAY_SET", "SSH_EXEC", "FIRMWARE_UPDATE"}
)
_PRESERVED_DEPLOYMENT_PROTOCOL_KEYS: frozenset[str] = frozenset(
    {
        "host",
        "ip_address",
        "port",
        "unit_id",
        "slave_id",
        "serial_port",
        "endpoint_url",
        "uplink_protocol",
    }
)
_COMPARABLE_SENSOR_FIELDS: tuple[str, ...] = (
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
)
_REGISTER_COMPARE_KEYS: tuple[str, ...] = (
    "function_code",
    "register_address",
    "register_offset",
    "register_count",
    "data_type",
    "word_order",
    "byte_order",
    "scale",
    "offset",
)


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _sha256_hex(payload: Any) -> str:
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _capability_spec(cap: Any) -> tuple[str, str, str]:
    if isinstance(cap, str):
        key = cap.strip().upper()
        return key, key.replace("_", " ").title(), "template"
    if isinstance(cap, dict):
        key = str(cap.get("key", "")).strip().upper()
        display = str(cap.get("display_name") or key.replace("_", " ").title()).strip()
        category = str(cap.get("category") or "template").strip()
        return key, display, category
    return "", "", "template"


def _user_label(user: Any | None) -> str | None:
    if user is None:
        return None
    first = getattr(user, "first_name", "") or ""
    last = getattr(user, "last_name", "") or ""
    full = f"{first} {last}".strip()
    return full or getattr(user, "email", None)


def _normalize_rm_for_compare(rm: dict[str, Any] | None) -> dict[str, Any] | None:
    if rm is None:
        return None
    return {k: rm.get(k) for k in _REGISTER_COMPARE_KEYS}


def _diff_sensor_dicts(old: dict[str, Any], new: dict[str, Any]) -> list[SensorFieldChange]:
    changes: list[SensorFieldChange] = []
    for field in _COMPARABLE_SENSOR_FIELDS:
        ov = old.get(field)
        nv = new.get(field)
        if field == "data_type":
            if str(ov or "").lower() != str(nv or "").lower():
                changes.append(SensorFieldChange(field=field, old_value=ov, new_value=nv))
        elif field == "register_mapping":
            if _normalize_rm_for_compare(ov) != _normalize_rm_for_compare(nv):
                changes.append(SensorFieldChange(field=field, old_value=ov, new_value=nv))
        elif ov != nv:
            changes.append(SensorFieldChange(field=field, old_value=ov, new_value=nv))
    return changes


def _sensor_to_dict(sensor: Sensor) -> dict[str, Any]:
    return {
        "id": sensor.id,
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
        "status": sensor.status,
        "is_active": bool(sensor.is_active),
        "source": sensor.source or "MANUAL",
        "template_version_id": sensor.template_version_id,
        "template_sensor_id": sensor.template_sensor_id,
    }


def _tpl_sensor_to_dict(
    ts: DeviceTemplateSensor,
    resolved_rm: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "code": ts.code,
        "name": ts.name,
        "sensor_type": ts.sensor_type,
        "unit": ts.unit,
        "data_type": ts.data_type,
        "min_value": ts.min_value,
        "max_value": ts.max_value,
        "default_value": ts.default_value,
        "sampling_interval": ts.sampling_interval,
        "calibration_scale": ts.calibration_scale,
        "calibration_offset": ts.calibration_offset,
        "register_mapping": resolved_rm,
        "is_required": bool(ts.is_required),
        "display_order": ts.display_order,
    }


def _resolve_device_unit_id(
    existing_pc_dict: dict[str, Any],
    existing_sensors: list[Sensor],
    deployment: DeploymentConfigInput | None,
) -> int | None:
    if deployment and deployment.unit_id is not None:
        return int(deployment.unit_id)
    if existing_pc_dict.get("unit_id") is not None:
        try:
            return int(existing_pc_dict["unit_id"])
        except (TypeError, ValueError):
            pass
    if existing_pc_dict.get("slave_id") is not None:
        try:
            return int(existing_pc_dict["slave_id"])
        except (TypeError, ValueError):
            pass
    for s in existing_sensors:
        rm = s.register_mapping
        if rm and rm.get("unit_id") is not None:
            try:
                return int(rm["unit_id"])
            except (TypeError, ValueError):
                pass
    return None


def _compare_template_sensor_sets(
    source_sensors: list[DeviceTemplateSensor],
    target_sensors: list[DeviceTemplateSensor],
) -> tuple[int, int, int, int]:
    """Return (added, modified, removed, unchanged) counts between two template versions."""
    src_map = {s.code.strip().upper(): s for s in source_sensors}
    tgt_map = {s.code.strip().upper(): s for s in target_sensors}
    added = modified = removed = unchanged = 0
    for code in set(src_map.keys()) | set(tgt_map.keys()):
        if code not in src_map:
            added += 1
        elif code not in tgt_map:
            removed += 1
        else:
            s_old = _tpl_sensor_to_dict(src_map[code], src_map[code].register_mapping)
            s_new = _tpl_sensor_to_dict(tgt_map[code], tgt_map[code].register_mapping)
            if _diff_sensor_dicts(s_old, s_new):
                modified += 1
            else:
                unchanged += 1
    return added, modified, removed, unchanged


class TemplateUpgradeEngine:
    def __init__(self, db: Session):
        self.db = db
        self.template_repo = DeviceTemplateRepository(db)
        self.version_repo = DeviceTemplateVersionRepository(db)
        self.sensor_repo = DeviceTemplateSensorRepository(db)
        self.assignment_repo = DeviceTemplateAssignmentRepository(db)
        self.snapshot_repo = DeviceTemplateSnapshotRepository(db)

    def _active_credential_count(self, device_id: str) -> int:
        count = self.db.scalar(
            select(func.count())
            .select_from(DeviceCredential)
            .where(
                DeviceCredential.device_id == device_id,
                DeviceCredential.is_active == True,  # noqa: E712
                DeviceCredential.revoked_at.is_(None),
            )
        )
        return int(count or 0)

    def _lock_device(self, device_id: str) -> Device:
        stmt = _apply_for_update(select(Device).where(Device.id == device_id), self.db, True)
        device = self.db.scalar(stmt)
        if device is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Resource not found.",
            )
        return device

    def _build_snapshot_payload(
        self,
        *,
        device: Device,
        assignment: DeviceTemplateAssignment | None,
        version: DeviceTemplateVersion,
        template: DeviceTemplate,
        sensors: list[Sensor],
        protocol_cfg: DeviceProtocolConfig | None,
        capabilities: list[DeviceCapability],
        active_credential_count: int,
    ) -> dict[str, Any]:
        safe_pc = sanitize_audit_details(
            sanitize_protocol_config_dict(
                _parse_json_dict(protocol_cfg.config_json if protocol_cfg else None)
            )
        )
        payload = {
            "schema_version": 1,
            "device": {
                "id": device.id,
                "code": device.code,
                "name": device.name,
                "ip_address": device.ip_address,
                "connectivity_protocol": device.connectivity_protocol,
                "gateway_transport_protocol": device.gateway_transport_protocol,
                "management_method": device.management_method,
            },
            "template": {
                "id": template.id,
                "code": template.code,
                "name": template.name,
            },
            "template_version": {
                "id": version.id,
                "version_number": version.version_number,
                "version_label": version.version_label,
                "connectivity_protocol": version.connectivity_protocol,
            },
            "assignment": (
                {
                    "id": assignment.id,
                    "template_version_id": assignment.template_version_id,
                    "assignment_source": assignment.assignment_source,
                    "application_status": assignment.application_status,
                    "configuration_fingerprint": assignment.configuration_fingerprint,
                }
                if assignment is not None
                else None
            ),
            "sensors": sorted(
                [_sensor_to_dict(s) for s in sensors],
                key=lambda item: item["code"],
            ),
            "protocol_config": (
                {
                    "protocol": protocol_cfg.protocol,
                    "communication_mode": protocol_cfg.communication_mode,
                    "config": safe_pc,
                }
                if protocol_cfg is not None
                else None
            ),
            "capabilities": sorted(
                [
                    {
                        "capability_key": c.capability_key,
                        "display_name": c.display_name,
                        "category": c.category,
                        "supported": bool(c.supported),
                        "source": c.source,
                        "is_active": bool(c.is_active),
                    }
                    for c in capabilities
                ],
                key=lambda item: item["capability_key"],
            ),
            "auth_summary": {
                "active_key_count": active_credential_count,
                "secrets_captured": False,
            },
        }
        return sanitize_audit_details(payload)

    def _create_snapshot_in_tx(
        self,
        *,
        device: Device,
        assignment: DeviceTemplateAssignment | None,
        version: DeviceTemplateVersion,
        template: DeviceTemplate,
        target_version_id: str | None,
        snapshot_type: str,
        reason: str | None,
        sensors: list[Sensor],
        protocol_cfg: DeviceProtocolConfig | None,
        capabilities: list[DeviceCapability],
        actor_id: str | None,
        actor_name: str | None,
        ip_address: str | None,
    ) -> DeviceTemplateSnapshot:
        cred_count = self._active_credential_count(device.id)
        payload = self._build_snapshot_payload(
            device=device,
            assignment=assignment,
            version=version,
            template=template,
            sensors=sensors,
            protocol_cfg=protocol_cfg,
            capabilities=capabilities,
            active_credential_count=cred_count,
        )
        canonical = _canonical_json(payload)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        snapshot = DeviceTemplateSnapshot(
            device_id=device.id,
            assignment_id=assignment.id if assignment else None,
            template_version_id=version.id,
            target_template_version_id=target_version_id,
            snapshot_type=snapshot_type,
            snapshot_reason=(reason.strip()[:255] if reason else None),
            snapshot_hash=digest,
            snapshot_json=canonical,
            created_by=actor_id,
            restored_count=0,
            is_active=True,
        )
        self.snapshot_repo.add(snapshot)

        record_template_audit(
            self.db,
            action=AUDIT_TEMPLATE_SNAPSHOT_CREATED,
            resource_type="device_template_snapshot",
            resource_id=snapshot.id,
            user_id=actor_id,
            user_name=actor_name,
            ip_address=ip_address,
            details={
                "device_id": device.id,
                "device_code": device.code,
                "snapshot_type": snapshot_type,
                "snapshot_hash": digest,
                "template_id": template.id,
                "template_version_id": version.id,
                "version_label": version.version_label,
                "target_template_version_id": target_version_id,
                "sensor_count": len(sensors),
                "active_credential_count": cred_count,
                "secrets_captured": False,
            },
        )
        return snapshot

    # ======================================================================
    # F2: Check for available published template updates
    # ======================================================================

    def get_available_updates(
        self,
        device_id: str,
        scope: AccessScope,
    ) -> DeviceTemplateUpdatesResponse:
        require_template_read(scope)
        device = TenantGuard.device(self.db, device_id, scope)
        active = self.assignment_repo.get_active_for_device(device.id)
        cred_count = self._active_credential_count(device.id)
        snapshot_count = self.snapshot_repo.count_for_device(device.id)
        latest_snap = self.snapshot_repo.get_latest_for_device(
            device.id,
            snapshot_type=SNAPSHOT_TYPE_PRE_UPGRADE,
        )

        if active is None or active.application_status != APPLICATION_STATUS_APPLIED:
            return DeviceTemplateUpdatesResponse(
                device_id=device.id,
                device_code=device.code,
                device_name=device.name,
                has_applied_template=False,
                update_available=False,
                rollback_available=latest_snap is not None,
                latest_snapshot_id=latest_snap.id if latest_snap else None,
                snapshot_count=snapshot_count,
                runtime_synchronized=False,
                credentials_provisioned=cred_count > 0,
            )

        current_ver = active.template_version
        template = current_ver.template
        current_sensors = self.sensor_repo.list_by_version(current_ver.id)
        pub_versions = self.version_repo.list_by_template(
            template.id,
            status=TEMPLATE_VERSION_STATUS_PUBLISHED,
            include_sensors=True,
        )

        available: list[AvailableTemplateVersion] = []
        latest_pub = pub_versions[0] if pub_versions else current_ver
        update_available = False
        for ver in pub_versions:
            added, modified, removed, unchanged = _compare_template_sensor_sets(
                current_sensors,
                list(ver.sensors or []),
            )
            is_newer = ver.version_number > current_ver.version_number
            if is_newer:
                update_available = True
            available.append(
                AvailableTemplateVersion(
                    template_version_id=ver.id,
                    version_number=ver.version_number,
                    version_label=ver.version_label,
                    status=ver.status,
                    connectivity_protocol=ver.connectivity_protocol,
                    sensor_count=len(ver.sensors or []),
                    published_at=ver.published_at,
                    change_notes=ver.change_notes,
                    sensors_added_count=added,
                    sensors_modified_count=modified,
                    sensors_removed_count=removed,
                    sensors_unchanged_count=unchanged,
                    is_newer=is_newer,
                    is_current=(ver.id == current_ver.id),
                )
            )

        return DeviceTemplateUpdatesResponse(
            device_id=device.id,
            device_code=device.code,
            device_name=device.name,
            has_applied_template=True,
            update_available=update_available,
            template_id=template.id,
            template_code=template.code,
            template_name=template.name,
            current_assignment_id=active.id,
            current_version_id=current_ver.id,
            current_version_number=current_ver.version_number,
            current_version_label=current_ver.version_label,
            current_sensor_count=len(current_sensors),
            latest_version_id=latest_pub.id if latest_pub else None,
            latest_version_number=latest_pub.version_number if latest_pub else None,
            latest_version_label=latest_pub.version_label if latest_pub else None,
            available_versions=available,
            rollback_available=latest_snap is not None,
            latest_snapshot_id=latest_snap.id if latest_snap else None,
            snapshot_count=snapshot_count,
            runtime_synchronized=False,
            credentials_provisioned=cred_count > 0,
        )

    # ======================================================================
    # INTERNAL: Build upgrade plan & deterministic fingerprint
    # ======================================================================

    def _build_upgrade_plan(
        self,
        *,
        device: Device,
        gateway: Gateway,
        active: DeviceTemplateAssignment,
        source_ver: DeviceTemplateVersion,
        target_ver: DeviceTemplateVersion,
        template: DeviceTemplate,
        target_tpl_sensors: list[DeviceTemplateSensor],
        existing_sensors: list[Sensor],
        existing_pc: DeviceProtocolConfig | None,
        existing_caps: list[DeviceCapability],
        deactivate_removed_sensors: bool,
        update_modified_sensors: bool,
        deployment: DeploymentConfigInput | None,
    ) -> TemplateUpgradePreviewResponse:
        conflicts: list[InheritanceConflict] = []
        warnings: list[str] = []
        protocol_diffs: list[ConfigurationDiffEntry] = []
        preserved_props: list[ConfigurationDiffEntry] = []

        # ── 1. Lifecycle, template, project & protocol gates ─────────────────
        if gateway.project_id != template.project_id:
            conflicts.append(
                InheritanceConflict(
                    code="CROSS_PROJECT_UPGRADE",
                    severity="BLOCKING",
                    classification=CHANGE_BLOCKED,
                    field="project_id",
                    existing_value=gateway.project_id,
                    proposed_value=template.project_id,
                    message="Device gateway and target template version belong to different projects.",
                    resolution="Select a template version belonging to the same project as the device.",
                )
            )
        if source_ver.template_id != target_ver.template_id:
            conflicts.append(
                InheritanceConflict(
                    code="DIFFERENT_TEMPLATE_UPGRADE",
                    severity="BLOCKING",
                    classification=CHANGE_BLOCKED,
                    field="template_id",
                    existing_value=source_ver.template_id,
                    proposed_value=target_ver.template_id,
                    message="Upgrades must target another published version of the same template.",
                    resolution="Choose a published version from the currently assigned template.",
                )
            )
        if template.status == TEMPLATE_STATUS_ARCHIVED:
            conflicts.append(
                InheritanceConflict(
                    code="TEMPLATE_ARCHIVED",
                    severity="BLOCKING",
                    classification=CHANGE_BLOCKED,
                    field="template.status",
                    existing_value=template.status,
                    proposed_value="ACTIVE",
                    message="Archived templates cannot be used for version upgrades.",
                    resolution="Use an active template version.",
                )
            )
        if target_ver.status != TEMPLATE_VERSION_STATUS_PUBLISHED:
            conflicts.append(
                InheritanceConflict(
                    code="VERSION_NOT_PUBLISHED",
                    severity="BLOCKING",
                    classification=CHANGE_BLOCKED,
                    field="target_version.status",
                    existing_value=target_ver.status,
                    proposed_value=TEMPLATE_VERSION_STATUS_PUBLISHED,
                    message=(
                        f"Only PUBLISHED template versions can be applied as upgrades "
                        f"(current status: '{target_ver.status}')."
                    ),
                    resolution="Publish the draft version before upgrading devices.",
                )
            )

        dev_proto = (device.connectivity_protocol or "").upper()
        tgt_proto = (target_ver.connectivity_protocol or "").upper()
        if dev_proto != tgt_proto:
            conflicts.append(
                InheritanceConflict(
                    code="PROTOCOL_MISMATCH",
                    severity="BLOCKING",
                    classification=CHANGE_BLOCKED,
                    field="connectivity_protocol",
                    existing_value=dev_proto,
                    proposed_value=tgt_proto,
                    message=(
                        f"Device protocol '{dev_proto}' does not match target template version "
                        f"protocol '{tgt_proto}'."
                    ),
                    resolution="Select a compatible template version matching the device protocol.",
                )
            )

        # ── 2. Protocol & preserved deployment properties ────────────────────
        existing_pc_dict = sanitize_protocol_config_dict(
            _parse_json_dict(existing_pc.config_json if existing_pc else None)
        )
        effective_unit_id = _resolve_device_unit_id(existing_pc_dict, existing_sensors, deployment)
        effective_host = (
            (deployment.host if deployment else None)
            or (deployment.ip_address if deployment else None)
            or existing_pc_dict.get("host")
            or device.ip_address
        )
        effective_port = (
            (deployment.port if deployment else None)
            or existing_pc_dict.get("port")
        )

        # Explicitly surface preserved deployment settings in preview
        for label, val in (
            ("ip_address / host", effective_host),
            ("port", effective_port),
            ("unit_id", effective_unit_id),
            ("serial_port", existing_pc_dict.get("serial_port")),
            ("endpoint_url", existing_pc_dict.get("endpoint_url")),
        ):
            if val is not None:
                preserved_props.append(
                    ConfigurationDiffEntry(
                        section="deployment",
                        field=label,
                        existing_value=val,
                        proposed_value=val,
                        classification=CHANGE_PRESERVE,
                        note="Device-specific connection setting preserved.",
                    )
                )
        cred_count = self._active_credential_count(device.id)
        preserved_props.append(
            ConfigurationDiffEntry(
                section="security",
                field="existing_credentials",
                existing_value=f"{cred_count} active",
                proposed_value=f"{cred_count} active",
                classification=CHANGE_PRESERVE,
                note="Credentials are never modified or exposed by upgrades.",
            )
        )

        tgt_pc = sanitize_protocol_config_dict(dict(target_ver.protocol_config or {}))
        for k, proposed_val in sorted(tgt_pc.items()):
            existing_val = existing_pc_dict.get(k)
            if k in _PRESERVED_DEPLOYMENT_PROTOCOL_KEYS and existing_val is not None:
                protocol_diffs.append(
                    ConfigurationDiffEntry(
                        section="protocol",
                        field=k,
                        existing_value=existing_val,
                        proposed_value=existing_val,
                        classification=CHANGE_PRESERVE,
                        note="Existing deployment setting preserved.",
                    )
                )
            elif existing_val is None:
                protocol_diffs.append(
                    ConfigurationDiffEntry(
                        section="protocol",
                        field=k,
                        existing_value=None,
                        proposed_value=proposed_val,
                        classification=CHANGE_CREATE,
                        note="New protocol default added from target version.",
                    )
                )
            elif existing_val == proposed_val:
                protocol_diffs.append(
                    ConfigurationDiffEntry(
                        section="protocol",
                        field=k,
                        existing_value=existing_val,
                        proposed_value=proposed_val,
                        classification=CHANGE_UNCHANGED,
                    )
                )
            else:
                protocol_diffs.append(
                    ConfigurationDiffEntry(
                        section="protocol",
                        field=k,
                        existing_value=existing_val,
                        proposed_value=existing_val,
                        classification=CHANGE_PRESERVE,
                        note=f"Device setting preserved (template default: {proposed_val}).",
                    )
                )

        # ── 3. Compare sensors (ADDED, UNCHANGED, MODIFIED, REMOVED, CONFLICT, CUSTOM)
        existing_by_code = {s.code.strip().upper(): s for s in existing_sensors}
        target_by_code = {ts.code.strip().upper(): ts for ts in target_tpl_sensors}

        sensors_added: list[UpgradeSensorPlanEntry] = []
        sensors_modified: list[UpgradeSensorPlanEntry] = []
        sensors_removed: list[UpgradeSensorPlanEntry] = []
        sensors_unchanged: list[UpgradeSensorPlanEntry] = []
        sensors_custom: list[UpgradeSensorPlanEntry] = []
        sensors_conflict: list[UpgradeSensorPlanEntry] = []

        overlap_entries: list[tuple[str, dict[str, Any] | None]] = []

        for norm_code in sorted(set(existing_by_code.keys()) | set(target_by_code.keys())):
            existing = existing_by_code.get(norm_code)
            ts = target_by_code.get(norm_code)

            if ts is not None:
                resolved_rm: dict[str, Any] | None = None
                if ts.register_mapping is not None:
                    raw_rm = dict(ts.register_mapping)
                    if tgt_proto in _MODBUS_PROTOCOLS and effective_unit_id is not None:
                        raw_rm["unit_id"] = int(effective_unit_id)
                    try:
                        resolved_rm = validate_modbus_register_mapping(
                            raw_rm,
                            version_protocol=tgt_proto,
                        )
                    except ValueError as exc:
                        conflicts.append(
                            InheritanceConflict(
                                code="INVALID_REGISTER_MAPPING",
                                severity="BLOCKING",
                                classification=CHANGE_BLOCKED,
                                field=f"sensors.{ts.code}.register_mapping",
                                proposed_value=raw_rm,
                                message=str(exc),
                                resolution="Fix the register mapping in a new published template version.",
                            )
                        )
                        resolved_rm = raw_rm

                ts_dict = _tpl_sensor_to_dict(ts, resolved_rm)

                if existing is None:
                    # Brand-new sensor to create
                    entry = UpgradeSensorPlanEntry(
                        code=ts.code,
                        name=ts.name,
                        sensor_type=ts.sensor_type,
                        unit=ts.unit,
                        data_type=ts.data_type,
                        min_value=ts.min_value,
                        max_value=ts.max_value,
                        default_value=ts.default_value,
                        sampling_interval=ts.sampling_interval,
                        calibration_scale=ts.calibration_scale,
                        calibration_offset=ts.calibration_offset,
                        register_mapping=resolved_rm,
                        is_required=bool(ts.is_required),
                        display_order=ts.display_order,
                        classification=UPGRADE_CHANGE_ADDED,
                        action="CREATE",
                        template_sensor_id=ts.id,
                        source=SENSOR_SOURCE_TEMPLATE,
                        note="New sensor introduced by target version.",
                    )
                    sensors_added.append(entry)
                    overlap_entries.append((ts.code, resolved_rm))
                elif not existing.is_active:
                    # Previously deactivated sensor with same code -> reactivate!
                    ex_dict = _sensor_to_dict(existing)
                    changes = _diff_sensor_dicts(ex_dict, ts_dict)
                    entry = UpgradeSensorPlanEntry(
                        code=ts.code,
                        name=ts.name,
                        sensor_type=ts.sensor_type,
                        unit=ts.unit,
                        data_type=ts.data_type,
                        min_value=ts.min_value,
                        max_value=ts.max_value,
                        default_value=ts.default_value,
                        sampling_interval=ts.sampling_interval,
                        calibration_scale=ts.calibration_scale,
                        calibration_offset=ts.calibration_offset,
                        register_mapping=resolved_rm,
                        is_required=bool(ts.is_required),
                        display_order=ts.display_order,
                        classification=UPGRADE_CHANGE_ADDED,
                        action="REACTIVATE",
                        existing_sensor_id=existing.id,
                        existing_sensor_status=existing.status,
                        existing_is_active=False,
                        template_sensor_id=ts.id,
                        source=SENSOR_SOURCE_TEMPLATE,
                        has_historical_readings=existing.last_reading_at is not None,
                        changed_fields=changes,
                        note="Reactivates previously deactivated sensor row, preserving UUID and history.",
                    )
                    sensors_added.append(entry)
                    overlap_entries.append((ts.code, resolved_rm))
                else:
                    # Existing ACTIVE sensor matching target code
                    ex_dict = _sensor_to_dict(existing)
                    changes = _diff_sensor_dicts(ex_dict, ts_dict)
                    is_tpl_owned = (existing.source or "MANUAL") == SENSOR_SOURCE_TEMPLATE
                    has_history = existing.last_reading_at is not None

                    data_type_changed = any(c.field == "data_type" for c in changes)
                    rm_changed = any(c.field == "register_mapping" for c in changes)

                    if not is_tpl_owned and (data_type_changed or rm_changed):
                        conflicts.append(
                            InheritanceConflict(
                                code="MANUAL_SENSOR_CONFLICT",
                                severity="BLOCKING",
                                classification=CHANGE_CONFLICT,
                                field=f"sensors.{existing.code}",
                                existing_value=ex_dict,
                                proposed_value=ts_dict,
                                message=(
                                    f"Manual/custom sensor '{existing.code}' conflicts with target "
                                    "template definition on data_type or register_mapping."
                                ),
                                resolution="Resolve the conflict manually before upgrading.",
                            )
                        )
                        sensors_conflict.append(
                            UpgradeSensorPlanEntry(
                                code=existing.code,
                                name=existing.name,
                                sensor_type=existing.sensor_type,
                                unit=existing.unit,
                                data_type=existing.data_type,
                                min_value=existing.min_value,
                                max_value=existing.max_value,
                                default_value=existing.default_value,
                                sampling_interval=existing.sampling_interval,
                                calibration_scale=existing.calibration_scale,
                                calibration_offset=existing.calibration_offset,
                                register_mapping=existing.register_mapping,
                                is_required=bool(ts.is_required),
                                display_order=ts.display_order,
                                classification=UPGRADE_CHANGE_CONFLICT,
                                action="BLOCK",
                                existing_sensor_id=existing.id,
                                existing_sensor_status=existing.status,
                                existing_is_active=True,
                                template_sensor_id=ts.id,
                                source=existing.source or "MANUAL",
                                has_historical_readings=has_history,
                                changed_fields=changes,
                                note="Manual sensor conflicts with template sensor.",
                            )
                        )
                        overlap_entries.append((existing.code, existing.register_mapping))
                    elif is_tpl_owned and data_type_changed and has_history:
                        conflicts.append(
                            InheritanceConflict(
                                code="HISTORICAL_DATA_TYPE_CHANGE",
                                severity="BLOCKING",
                                classification=CHANGE_CONFLICT,
                                field=f"sensors.{existing.code}.data_type",
                                existing_value=existing.data_type,
                                proposed_value=ts.data_type,
                                message=(
                                    f"Sensor '{existing.code}' has historical readings and cannot "
                                    f"change data_type from '{existing.data_type}' to '{ts.data_type}'."
                                ),
                                resolution="Keep compatible data types or introduce a new sensor code.",
                            )
                        )
                        sensors_conflict.append(
                            UpgradeSensorPlanEntry(
                                code=existing.code,
                                name=existing.name,
                                sensor_type=existing.sensor_type,
                                unit=existing.unit,
                                data_type=existing.data_type,
                                min_value=existing.min_value,
                                max_value=existing.max_value,
                                default_value=existing.default_value,
                                sampling_interval=existing.sampling_interval,
                                calibration_scale=existing.calibration_scale,
                                calibration_offset=existing.calibration_offset,
                                register_mapping=existing.register_mapping,
                                is_required=bool(ts.is_required),
                                display_order=ts.display_order,
                                classification=UPGRADE_CHANGE_CONFLICT,
                                action="BLOCK",
                                existing_sensor_id=existing.id,
                                existing_sensor_status=existing.status,
                                existing_is_active=True,
                                template_sensor_id=ts.id,
                                source=existing.source or SENSOR_SOURCE_TEMPLATE,
                                has_historical_readings=True,
                                changed_fields=changes,
                                note="Incompatible data_type change blocked to protect historical telemetry.",
                            )
                        )
                        overlap_entries.append((existing.code, existing.register_mapping))
                    elif not is_tpl_owned:
                        # Manual sensor with compatible data type/register -> preserve as CUSTOM
                        sensors_custom.append(
                            UpgradeSensorPlanEntry(
                                code=existing.code,
                                name=existing.name,
                                sensor_type=existing.sensor_type,
                                unit=existing.unit,
                                data_type=existing.data_type,
                                min_value=existing.min_value,
                                max_value=existing.max_value,
                                default_value=existing.default_value,
                                sampling_interval=existing.sampling_interval,
                                calibration_scale=existing.calibration_scale,
                                calibration_offset=existing.calibration_offset,
                                register_mapping=existing.register_mapping,
                                is_required=bool(ts.is_required),
                                display_order=ts.display_order,
                                classification=UPGRADE_CHANGE_CUSTOM,
                                action="PRESERVE",
                                existing_sensor_id=existing.id,
                                existing_sensor_status=existing.status,
                                existing_is_active=True,
                                template_sensor_id=ts.id,
                                source=existing.source or "MANUAL",
                                has_historical_readings=has_history,
                                changed_fields=changes,
                                note="Existing manual sensor preserved untouched.",
                            )
                        )
                        overlap_entries.append((existing.code, existing.register_mapping))
                    elif changes:
                        action = "UPDATE" if update_modified_sensors else "KEEP"
                        sensors_modified.append(
                            UpgradeSensorPlanEntry(
                                code=ts.code,
                                name=ts.name,
                                sensor_type=ts.sensor_type,
                                unit=ts.unit,
                                data_type=ts.data_type,
                                min_value=ts.min_value,
                                max_value=ts.max_value,
                                default_value=ts.default_value,
                                sampling_interval=ts.sampling_interval,
                                calibration_scale=ts.calibration_scale,
                                calibration_offset=ts.calibration_offset,
                                register_mapping=resolved_rm,
                                is_required=bool(ts.is_required),
                                display_order=ts.display_order,
                                classification=UPGRADE_CHANGE_MODIFIED,
                                action=action,
                                existing_sensor_id=existing.id,
                                existing_sensor_status=existing.status,
                                existing_is_active=True,
                                template_sensor_id=ts.id,
                                source=SENSOR_SOURCE_TEMPLATE,
                                has_historical_readings=has_history,
                                changed_fields=changes,
                                note=(
                                    "Template-managed sensor will be updated in place (UUID and history preserved)."
                                    if action == "UPDATE"
                                    else "Existing sensor retained without applying template modifications."
                                ),
                            )
                        )
                        overlap_entries.append(
                            (
                                ts.code,
                                resolved_rm if action == "UPDATE" else existing.register_mapping,
                            )
                        )
                    else:
                        sensors_unchanged.append(
                            UpgradeSensorPlanEntry(
                                code=existing.code,
                                name=existing.name,
                                sensor_type=existing.sensor_type,
                                unit=existing.unit,
                                data_type=existing.data_type,
                                min_value=existing.min_value,
                                max_value=existing.max_value,
                                default_value=existing.default_value,
                                sampling_interval=existing.sampling_interval,
                                calibration_scale=existing.calibration_scale,
                                calibration_offset=existing.calibration_offset,
                                register_mapping=existing.register_mapping,
                                is_required=bool(ts.is_required),
                                display_order=ts.display_order,
                                classification=UPGRADE_CHANGE_UNCHANGED,
                                action="KEEP",
                                existing_sensor_id=existing.id,
                                existing_sensor_status=existing.status,
                                existing_is_active=True,
                                template_sensor_id=ts.id,
                                source=SENSOR_SOURCE_TEMPLATE,
                                has_historical_readings=has_history,
                                note="Identical to target template version.",
                            )
                        )
                        overlap_entries.append((existing.code, existing.register_mapping))
            else:
                # Existing sensor NOT present in target template version
                assert existing is not None
                if not existing.is_active:
                    # Already deactivated historical sensor; leave untouched
                    continue
                is_tpl_owned = (existing.source or "MANUAL") == SENSOR_SOURCE_TEMPLATE
                has_history = existing.last_reading_at is not None
                if is_tpl_owned:
                    action = "DEACTIVATE" if deactivate_removed_sensors else "KEEP"
                    sensors_removed.append(
                        UpgradeSensorPlanEntry(
                            code=existing.code,
                            name=existing.name,
                            sensor_type=existing.sensor_type,
                            unit=existing.unit,
                            data_type=existing.data_type,
                            min_value=existing.min_value,
                            max_value=existing.max_value,
                            default_value=existing.default_value,
                            sampling_interval=existing.sampling_interval,
                            calibration_scale=existing.calibration_scale,
                            calibration_offset=existing.calibration_offset,
                            register_mapping=existing.register_mapping,
                            is_required=False,
                            display_order=999,
                            classification=UPGRADE_CHANGE_REMOVED,
                            action=action,
                            existing_sensor_id=existing.id,
                            existing_sensor_status=existing.status,
                            existing_is_active=True,
                            template_sensor_id=existing.template_sensor_id,
                            source=existing.source or SENSOR_SOURCE_TEMPLATE,
                            has_historical_readings=has_history,
                            note=(
                                "Safely deactivated (not deleted); historical telemetry preserved."
                                if action == "DEACTIVATE"
                                else "Retained active per operator selection."
                            ),
                        )
                    )
                    if action == "KEEP":
                        overlap_entries.append((existing.code, existing.register_mapping))
                else:
                    sensors_custom.append(
                        UpgradeSensorPlanEntry(
                            code=existing.code,
                            name=existing.name,
                            sensor_type=existing.sensor_type,
                            unit=existing.unit,
                            data_type=existing.data_type,
                            min_value=existing.min_value,
                            max_value=existing.max_value,
                            default_value=existing.default_value,
                            sampling_interval=existing.sampling_interval,
                            calibration_scale=existing.calibration_scale,
                            calibration_offset=existing.calibration_offset,
                            register_mapping=existing.register_mapping,
                            is_required=False,
                            display_order=999,
                            classification=UPGRADE_CHANGE_CUSTOM,
                            action="PRESERVE",
                            existing_sensor_id=existing.id,
                            existing_sensor_status=existing.status,
                            existing_is_active=True,
                            template_sensor_id=None,
                            source=existing.source or "MANUAL",
                            has_historical_readings=has_history,
                            note="Device-specific manual sensor preserved untouched.",
                        )
                    )
                    overlap_entries.append((existing.code, existing.register_mapping))

        # Check register overlaps across all proposed active sensors
        if tgt_proto in _MODBUS_PROTOCOLS and overlap_entries:
            try:
                validate_register_overlaps(overlap_entries)
            except ValueError as exc:
                conflicts.append(
                    InheritanceConflict(
                        code="REGISTER_OVERLAP",
                        severity="BLOCKING",
                        classification=CHANGE_CONFLICT,
                        field="sensors.register_mapping",
                        message=str(exc),
                        resolution="Resolve overlapping Modbus register addresses before upgrading.",
                    )
                )

        # ── 4. Capabilities plan ─────────────────────────────────────────────
        existing_cap_keys = {c.capability_key.strip().upper(): c for c in existing_caps}
        capabilities_plan: list[CapabilityPlanEntry] = []
        seen_cap_keys: set[str] = set()
        for raw_cap in target_ver.capabilities:
            key, display_name, category = _capability_spec(raw_cap)
            if not key or key in seen_cap_keys:
                continue
            seen_cap_keys.add(key)
            if key in existing_cap_keys:
                ex = existing_cap_keys[key]
                capabilities_plan.append(
                    CapabilityPlanEntry(
                        capability_key=key,
                        display_name=ex.display_name,
                        category=ex.category,
                        supported=bool(ex.supported),
                        classification=CHANGE_UNCHANGED,
                        note="Already present on device.",
                    )
                )
            else:
                note = None
                if key in _PRIVILEGED_CAPABILITIES:
                    note = "Declared as metadata only; does not grant remote command authorization."
                    warnings.append(
                        f"Capability '{key}' will be declared without granting privileged permissions."
                    )
                capabilities_plan.append(
                    CapabilityPlanEntry(
                        capability_key=key,
                        display_name=display_name,
                        category=category,
                        supported=True,
                        classification=CHANGE_CREATE,
                        note=note,
                    )
                )
        for key, ex in sorted(existing_cap_keys.items()):
            if key not in seen_cap_keys:
                capabilities_plan.append(
                    CapabilityPlanEntry(
                        capability_key=key,
                        display_name=ex.display_name,
                        category=ex.category,
                        supported=bool(ex.supported),
                        classification=CHANGE_PRESERVE,
                        note="Existing device capability preserved.",
                    )
                )

        # ── 5. Metrics, warnings & fingerprint ───────────────────────────────
        current_active_count = sum(1 for s in existing_sensors if s.is_active)
        reactivated_count = sum(1 for s in sensors_added if s.action == "REACTIVATE")
        deactivated_count = sum(1 for s in sensors_removed if s.action == "DEACTIVATE")
        proposed_active_count = current_active_count + len(sensors_added) - deactivated_count

        if sensors_removed and deactivate_removed_sensors:
            warnings.append(
                f"{deactivated_count} sensor(s) removed in target version will be deactivated "
                "(not deleted) to preserve historical telemetry."
            )
        if target_ver.version_number < source_ver.version_number:
            warnings.append(
                f"Target version v{target_ver.version_label} is older than current "
                f"v{source_ver.version_label} (downgrade). Review carefully before applying."
            )
        warnings.append(
            "Database configuration only: PC2 runtime synchronization, credential issuance, "
            "and device activation are NOT performed by this operation."
        )

        sensors_plan = (
            sensors_conflict
            + sensors_added
            + sensors_modified
            + sensors_removed
            + sensors_unchanged
            + sensors_custom
        )

        fp_payload = {
            "op": "UPGRADE",
            "device_id": device.id,
            "active_assignment_id": active.id,
            "source_version_id": source_ver.id,
            "target_version_id": target_ver.id,
            "target_version_status": target_ver.status,
            "deactivate_removed_sensors": deactivate_removed_sensors,
            "update_modified_sensors": update_modified_sensors,
            "existing_sensors": [
                {
                    "id": s.id,
                    "code": s.code,
                    "is_active": bool(s.is_active),
                    "status": s.status,
                    "data_type": s.data_type,
                    "unit": s.unit,
                    "calibration_scale": s.calibration_scale,
                    "calibration_offset": s.calibration_offset,
                    "register_mapping": s.register_mapping,
                    "source": s.source,
                }
                for s in sorted(existing_sensors, key=lambda x: x.code)
            ],
            "target_sensors": [
                {
                    "id": ts.id,
                    "code": ts.code,
                    "data_type": ts.data_type,
                    "unit": ts.unit,
                    "calibration_scale": ts.calibration_scale,
                    "calibration_offset": ts.calibration_offset,
                    "register_mapping": ts.register_mapping,
                }
                for ts in sorted(target_tpl_sensors, key=lambda x: x.code)
            ],
            "existing_protocol_config": existing_pc_dict,
            "existing_capabilities": sorted(existing_cap_keys.keys()),
            "effective_unit_id": effective_unit_id,
        }
        fingerprint = _sha256_hex(fp_payload)

        already_at_target = (
            active.template_version_id == target_ver.id
            and active.application_status == APPLICATION_STATUS_APPLIED
            and len(sensors_added) == 0
            and not any(s.action == "UPDATE" for s in sensors_modified)
            and not any(s.action == "DEACTIVATE" for s in sensors_removed)
            and not any(c.classification == CHANGE_CREATE for c in capabilities_plan)
            and not any(d.classification == CHANGE_CREATE for d in protocol_diffs)
        )
        blocking_issues = [c.message for c in conflicts if c.severity == "BLOCKING"]
        can_apply = len(blocking_issues) == 0

        return TemplateUpgradePreviewResponse(
            configuration_fingerprint=fingerprint,
            can_apply=can_apply,
            mutated=False,
            applied_to_runtime=False,
            already_at_target=already_at_target,
            device_id=device.id,
            device_code=device.code,
            device_name=device.name,
            device_protocol=dev_proto,
            template_id=template.id,
            template_code=template.code,
            template_name=template.name,
            current_assignment_id=active.id,
            source_version_id=source_ver.id,
            source_version_number=source_ver.version_number,
            source_version_label=source_ver.version_label,
            target_version_id=target_ver.id,
            target_version_number=target_ver.version_number,
            target_version_label=target_ver.version_label,
            target_version_status=target_ver.status,
            metrics=UpgradeOverviewMetrics(
                current_active_sensors=current_active_count,
                proposed_active_sensors=proposed_active_count,
                sensors_added=len(sensors_added),
                sensors_reactivated=reactivated_count,
                sensors_modified=len(sensors_modified),
                sensors_removed=len(sensors_removed),
                sensors_unchanged=len(sensors_unchanged),
                custom_sensors_preserved=len(sensors_custom),
                conflicts_count=len(conflicts),
            ),
            sensors_plan=sensors_plan,
            sensors_added=sensors_added,
            sensors_modified=sensors_modified,
            sensors_removed=sensors_removed,
            sensors_unchanged=sensors_unchanged,
            sensors_custom=sensors_custom,
            sensors_conflict=sensors_conflict,
            protocol_diffs=protocol_diffs,
            capabilities_plan=capabilities_plan,
            preserved_properties=preserved_props,
            conflicts=conflicts,
            blocking_issues=blocking_issues,
            warnings=warnings,
            credentials_preserved=True,
            historical_telemetry_preserved=True,
            deactivate_removed_sensors=deactivate_removed_sensors,
            update_modified_sensors=update_modified_sensors,
        )

    # ======================================================================
    # F2: PUBLIC — Upgrade preview (zero DB mutation)
    # ======================================================================

    def preview_upgrade(
        self,
        device_id: str,
        payload: TemplateUpgradePreviewRequest,
        scope: AccessScope,
    ) -> TemplateUpgradePreviewResponse:
        require_template_read(scope)
        device = TenantGuard.device(self.db, device_id, scope)
        target_ver = TenantGuard.device_template_version(
            self.db,
            payload.target_version_id,
            scope,
        )
        active = self.assignment_repo.get_active_for_device(device.id)
        if active is None or active.application_status != APPLICATION_STATUS_APPLIED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Device does not have an active APPLIED template assignment to upgrade.",
            )
        source_ver = active.template_version
        template = self.template_repo.get_by_id(target_ver.template_id)
        assert template is not None
        gateway = self.db.get(Gateway, device.gateway_id)
        assert gateway is not None

        target_tpl_sensors = self.sensor_repo.list_by_version(target_ver.id)
        existing_sensors = list(
            self.db.scalars(select(Sensor).where(Sensor.device_id == device.id)).all()
        )
        existing_pc = self.db.scalar(
            select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == device.id)
        )
        existing_caps = list(
            self.db.scalars(
                select(DeviceCapability).where(DeviceCapability.device_id == device.id)
            ).all()
        )

        return self._build_upgrade_plan(
            device=device,
            gateway=gateway,
            active=active,
            source_ver=source_ver,
            target_ver=target_ver,
            template=template,
            target_tpl_sensors=target_tpl_sensors,
            existing_sensors=existing_sensors,
            existing_pc=existing_pc,
            existing_caps=existing_caps,
            deactivate_removed_sensors=payload.deactivate_removed_sensors,
            update_modified_sensors=payload.update_modified_sensors,
            deployment=payload.deployment,
        )

    # ======================================================================
    # F4: PUBLIC — Transactional upgrade execution
    # ======================================================================

    def apply_upgrade(
        self,
        device_id: str,
        payload: TemplateUpgradeApplyRequest,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[TemplateUpgradeResultResponse, bool]:
        require_template_admin(scope)
        TenantGuard.device(self.db, device_id, scope)
        TenantGuard.device_template_version(self.db, payload.target_version_id, scope)

        # Lock resources to serialize concurrent upgrades on the same device.
        device = self._lock_device(device_id)
        gateway = self.db.get(Gateway, device.gateway_id)
        assert gateway is not None
        active = self.assignment_repo.get_active_for_device(device.id, for_update=True)
        if active is None or active.application_status != APPLICATION_STATUS_APPLIED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Device does not have an active APPLIED template assignment to upgrade.",
            )
        source_ver = self.version_repo.get_by_id(active.template_version_id, for_update=True)
        assert source_ver is not None
        target_ver = self.version_repo.get_by_id(payload.target_version_id, for_update=True)
        assert target_ver is not None
        template = self.template_repo.get_by_id(target_ver.template_id, for_update=True)
        assert template is not None

        target_tpl_sensors = self.sensor_repo.list_by_version(target_ver.id)
        existing_sensors = list(
            self.db.scalars(
                _apply_for_update(
                    select(Sensor).where(Sensor.device_id == device.id),
                    self.db,
                    True,
                )
            ).all()
        )
        existing_pc = self.db.scalar(
            _apply_for_update(
                select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == device.id),
                self.db,
                True,
            )
        )
        existing_caps = list(
            self.db.scalars(
                select(DeviceCapability).where(DeviceCapability.device_id == device.id)
            ).all()
        )

        plan = self._build_upgrade_plan(
            device=device,
            gateway=gateway,
            active=active,
            source_ver=source_ver,
            target_ver=target_ver,
            template=template,
            target_tpl_sensors=target_tpl_sensors,
            existing_sensors=existing_sensors,
            existing_pc=existing_pc,
            existing_caps=existing_caps,
            deactivate_removed_sensors=payload.deactivate_removed_sensors,
            update_modified_sensors=payload.update_modified_sensors,
            deployment=payload.deployment,
        )

        # Idempotent replay if already upgraded to the exact target version with zero pending work
        if plan.already_at_target:
            saved = active.applied_summary or {}
            summary = TemplateUpgradeSummary(
                sensors_created=0,
                sensors_reactivated=0,
                sensors_updated=0,
                sensors_deactivated=0,
                sensors_unchanged=plan.metrics.sensors_unchanged,
                custom_sensors_preserved=plan.metrics.custom_sensors_preserved,
                capabilities_created=0,
                capabilities_preserved=len(plan.capabilities_plan),
                protocol_config_updated=False,
            )
            _ = saved
            return (
                TemplateUpgradeResultResponse(
                    device_id=device.id,
                    device_code=device.code,
                    device_name=device.name,
                    gateway_id=device.gateway_id,
                    project_id=gateway.project_id,
                    previous_assignment_id=None,
                    assignment_id=active.id,
                    snapshot_id=None,
                    snapshot_hash=None,
                    template_id=template.id,
                    template_code=template.code,
                    template_name=template.name,
                    source_version_id=source_ver.id,
                    source_version_label=source_ver.version_label,
                    target_version_id=target_ver.id,
                    target_version_number=target_ver.version_number,
                    target_version_label=target_ver.version_label,
                    assignment_status=active.status,
                    application_status=active.application_status,
                    assignment_source=active.assignment_source,
                    configuration_applied=True,
                    runtime_synchronized=False,
                    credentials_provisioned=self._active_credential_count(device.id) > 0,
                    idempotent_replay=True,
                    configuration_fingerprint=active.configuration_fingerprint or plan.configuration_fingerprint,
                    applied_at=active.applied_at or active.assigned_at,
                    applied_by=active.applied_by,
                    summary=summary,
                    warnings=["Idempotent replay: device is already on this template version."],
                ),
                False,
            )

        # Reject stale preview fingerprint
        if payload.expected_fingerprint != plan.configuration_fingerprint:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Upgrade preview fingerprint is stale because template or device state changed; re-run preview before applying.",
            )

        if not plan.can_apply:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="; ".join(plan.blocking_issues) or "Upgrade blocked by conflicts.",
            )

        now = utcnow()
        existing_by_id = {s.id: s for s in existing_sensors}
        source_template = source_ver.template or template

        try:
            # 1. Capture immutable PRE_UPGRADE snapshot (secret-free)
            snapshot = self._create_snapshot_in_tx(
                device=device,
                assignment=active,
                version=source_ver,
                template=source_template,
                target_version_id=target_ver.id,
                snapshot_type=SNAPSHOT_TYPE_PRE_UPGRADE,
                reason=payload.reason or f"Pre-upgrade snapshot v{source_ver.version_label} -> v{target_ver.version_label}",
                sensors=existing_sensors,
                protocol_cfg=existing_pc,
                capabilities=existing_caps,
                actor_id=actor_id,
                actor_name=actor_name,
                ip_address=ip_address,
            )

            # 2. Apply sensor changes
            sensors_created = 0
            sensors_reactivated = 0
            sensors_updated = 0
            sensors_deactivated = 0
            created_codes: list[str] = []
            reactivated_codes: list[str] = []
            updated_codes: list[str] = []
            deactivated_codes: list[str] = []

            for sp in plan.sensors_added:
                if sp.action == "REACTIVATE" and sp.existing_sensor_id:
                    s = existing_by_id[sp.existing_sensor_id]
                    s.name = sp.name
                    s.sensor_type = sp.sensor_type
                    s.unit = sp.unit
                    s.data_type = sp.data_type
                    s.min_value = sp.min_value
                    s.max_value = sp.max_value
                    s.default_value = sp.default_value
                    s.sampling_interval = sp.sampling_interval
                    s.calibration_scale = sp.calibration_scale
                    s.calibration_offset = sp.calibration_offset
                    s.register_mapping_json = (
                        json.dumps(sp.register_mapping)
                        if sp.register_mapping is not None
                        else None
                    )
                    s.source = SENSOR_SOURCE_TEMPLATE
                    s.template_version_id = target_ver.id
                    s.template_sensor_id = sp.template_sensor_id
                    s.status = "ACTIVE"
                    s.is_active = True
                    sensors_reactivated += 1
                    reactivated_codes.append(s.code)
                else:
                    self.db.add(
                        Sensor(
                            device_id=device.id,
                            code=sp.code,
                            name=sp.name,
                            sensor_type=sp.sensor_type,
                            unit=sp.unit,
                            data_type=sp.data_type,
                            min_value=sp.min_value,
                            max_value=sp.max_value,
                            default_value=sp.default_value,
                            sampling_interval=sp.sampling_interval,
                            calibration_scale=sp.calibration_scale,
                            calibration_offset=sp.calibration_offset,
                            register_mapping_json=(
                                json.dumps(sp.register_mapping)
                                if sp.register_mapping is not None
                                else None
                            ),
                            status="ACTIVE",
                            last_reading_at=None,
                            source=SENSOR_SOURCE_TEMPLATE,
                            template_version_id=target_ver.id,
                            template_sensor_id=sp.template_sensor_id,
                            is_active=True,
                        )
                    )
                    sensors_created += 1
                    created_codes.append(sp.code)

            for sp in plan.sensors_modified:
                if sp.action == "UPDATE" and sp.existing_sensor_id:
                    s = existing_by_id[sp.existing_sensor_id]
                    s.name = sp.name
                    s.sensor_type = sp.sensor_type
                    s.unit = sp.unit
                    s.data_type = sp.data_type
                    s.min_value = sp.min_value
                    s.max_value = sp.max_value
                    s.default_value = sp.default_value
                    s.sampling_interval = sp.sampling_interval
                    s.calibration_scale = sp.calibration_scale
                    s.calibration_offset = sp.calibration_offset
                    s.register_mapping_json = (
                        json.dumps(sp.register_mapping)
                        if sp.register_mapping is not None
                        else None
                    )
                    s.template_version_id = target_ver.id
                    s.template_sensor_id = sp.template_sensor_id
                    sensors_updated += 1
                    updated_codes.append(s.code)

            for sp in plan.sensors_removed:
                if sp.action == "DEACTIVATE" and sp.existing_sensor_id:
                    s = existing_by_id[sp.existing_sensor_id]
                    s.is_active = False
                    s.status = "INACTIVE"
                    sensors_deactivated += 1
                    deactivated_codes.append(s.code)

            # 3. Merge ONLY missing non-deployment protocol defaults
            protocol_updated = False
            tgt_pc = sanitize_protocol_config_dict(dict(target_ver.protocol_config or {}))
            if existing_pc is not None and tgt_pc:
                cur_cfg = sanitize_protocol_config_dict(_parse_json_dict(existing_pc.config_json))
                changed = False
                for k, v in tgt_pc.items():
                    if k not in cur_cfg or cur_cfg[k] is None:
                        cur_cfg[k] = v
                        changed = True
                if changed:
                    existing_pc.config_json = json.dumps(cur_cfg)
                    existing_pc.last_validated_at = now
                    existing_pc.last_validation_status = "TEMPLATE_UPGRADED"
                    protocol_updated = True

            # 4. Merge missing capabilities
            caps_created = 0
            caps_preserved = 0
            created_cap_keys: list[str] = []
            for cp in plan.capabilities_plan:
                if cp.classification == CHANGE_CREATE:
                    self.db.add(
                        DeviceCapability(
                            device_id=device.id,
                            capability_key=cp.capability_key,
                            display_name=cp.display_name,
                            category=cp.category,
                            supported=True,
                            source="template",
                            is_active=True,
                        )
                    )
                    caps_created += 1
                    created_cap_keys.append(cp.capability_key)
                else:
                    caps_preserved += 1

            summary = TemplateUpgradeSummary(
                sensors_created=sensors_created,
                sensors_reactivated=sensors_reactivated,
                sensors_updated=sensors_updated,
                sensors_deactivated=sensors_deactivated,
                sensors_unchanged=plan.metrics.sensors_unchanged,
                custom_sensors_preserved=plan.metrics.custom_sensors_preserved,
                capabilities_created=caps_created,
                capabilities_preserved=caps_preserved,
                protocol_config_updated=protocol_updated,
            )

            # 5. Close previous active assignment and flush before creating new ACTIVE row
            previous_assignment_id = active.id
            active.status = ASSIGNMENT_STATUS_SUPERSEDED
            active.ended_at = now
            self.db.flush()

            new_assignment = DeviceTemplateAssignment(
                device_id=device.id,
                template_version_id=target_ver.id,
                assigned_by=actor_id,
                assigned_at=now,
                assignment_source=ASSIGNMENT_SOURCE_UPGRADE,
                status=ASSIGNMENT_STATUS_ACTIVE,
                ended_at=None,
                application_status=APPLICATION_STATUS_APPLIED,
                applied_at=now,
                applied_by=actor_id,
                configuration_fingerprint=plan.configuration_fingerprint,
                applied_summary_json=summary.model_dump_json(),
                idempotency_key=None,
                is_active=True,
            )
            self.assignment_repo.add(new_assignment)

            # 6. Transactional audit events
            base_details = {
                "project_id": gateway.project_id,
                "gateway_id": device.gateway_id,
                "device_id": device.id,
                "device_code": device.code,
                "template_id": template.id,
                "template_code": template.code,
                "source_version_id": source_ver.id,
                "source_version_label": source_ver.version_label,
                "target_version_id": target_ver.id,
                "target_version_label": target_ver.version_label,
                "snapshot_id": snapshot.id,
                "snapshot_hash": snapshot.snapshot_hash,
                "configuration_fingerprint": plan.configuration_fingerprint,
                "runtime_synchronized": False,
            }
            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_ASSIGNMENT_SUPERSEDED,
                resource_type="device_template_assignment",
                resource_id=previous_assignment_id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={
                    **base_details,
                    "superseded_by_assignment_id": new_assignment.id,
                },
            )
            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_UPGRADE_APPLIED,
                resource_type="device_template_assignment",
                resource_id=new_assignment.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={**base_details, "summary": summary.model_dump()},
            )
            if created_codes:
                record_template_audit(
                    self.db,
                    action=AUDIT_TEMPLATE_SENSORS_INSTANTIATED,
                    resource_type="device",
                    resource_id=device.id,
                    user_id=actor_id,
                    user_name=actor_name,
                    ip_address=ip_address,
                    details={**base_details, "sensor_codes": created_codes},
                )
            if reactivated_codes:
                record_template_audit(
                    self.db,
                    action=AUDIT_TEMPLATE_SENSOR_REACTIVATED,
                    resource_type="device",
                    resource_id=device.id,
                    user_id=actor_id,
                    user_name=actor_name,
                    ip_address=ip_address,
                    details={**base_details, "sensor_codes": reactivated_codes},
                )
            if updated_codes:
                record_template_audit(
                    self.db,
                    action=AUDIT_DEVICE_SENSOR_UPDATED_BY_TEMPLATE,
                    resource_type="device",
                    resource_id=device.id,
                    user_id=actor_id,
                    user_name=actor_name,
                    ip_address=ip_address,
                    details={**base_details, "sensor_codes": updated_codes},
                )
            if deactivated_codes:
                record_template_audit(
                    self.db,
                    action=AUDIT_TEMPLATE_SENSOR_DEACTIVATED,
                    resource_type="device",
                    resource_id=device.id,
                    user_id=actor_id,
                    user_name=actor_name,
                    ip_address=ip_address,
                    details={**base_details, "sensor_codes": deactivated_codes},
                )
            if protocol_updated:
                record_template_audit(
                    self.db,
                    action=AUDIT_TEMPLATE_PROTOCOL_DEFAULTS_APPLIED,
                    resource_type="device",
                    resource_id=device.id,
                    user_id=actor_id,
                    user_name=actor_name,
                    ip_address=ip_address,
                    details={**base_details, "protocol": target_ver.connectivity_protocol},
                )
            if created_cap_keys:
                record_template_audit(
                    self.db,
                    action=AUDIT_TEMPLATE_CAPABILITIES_APPLIED,
                    resource_type="device",
                    resource_id=device.id,
                    user_id=actor_id,
                    user_name=actor_name,
                    ip_address=ip_address,
                    details={**base_details, "capability_keys": created_cap_keys},
                )

            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Concurrent template upgrade conflict; transaction rolled back cleanly.",
            ) from exc
        except Exception:
            self.db.rollback()
            raise

        return (
            TemplateUpgradeResultResponse(
                device_id=device.id,
                device_code=device.code,
                device_name=device.name,
                gateway_id=device.gateway_id,
                project_id=gateway.project_id,
                previous_assignment_id=previous_assignment_id,
                assignment_id=new_assignment.id,
                snapshot_id=snapshot.id,
                snapshot_hash=snapshot.snapshot_hash,
                template_id=template.id,
                template_code=template.code,
                template_name=template.name,
                source_version_id=source_ver.id,
                source_version_label=source_ver.version_label,
                target_version_id=target_ver.id,
                target_version_number=target_ver.version_number,
                target_version_label=target_ver.version_label,
                assignment_status=new_assignment.status,
                application_status=new_assignment.application_status,
                assignment_source=new_assignment.assignment_source,
                configuration_applied=True,
                runtime_synchronized=False,
                credentials_provisioned=self._active_credential_count(device.id) > 0,
                idempotent_replay=False,
                configuration_fingerprint=plan.configuration_fingerprint,
                applied_at=new_assignment.applied_at or now,
                applied_by=new_assignment.applied_by,
                summary=summary,
                warnings=plan.warnings,
            ),
            True,
        )

    # ======================================================================
    # INTERNAL: Build rollback plan & deterministic fingerprint
    # ======================================================================

    def _resolve_snapshot(
        self,
        device_id: str,
        snapshot_id: str | None,
        *,
        for_update: bool = False,
    ) -> DeviceTemplateSnapshot:
        if snapshot_id:
            snap = self.snapshot_repo.get_by_id_for_device(
                snapshot_id,
                device_id,
                for_update=for_update,
            )
            if snap is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Configuration snapshot not found for this device.",
                )
            return snap
        snap = self.snapshot_repo.get_latest_for_device(
            device_id,
            snapshot_type=SNAPSHOT_TYPE_PRE_UPGRADE,
            for_update=for_update,
        )
        if snap is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No pre-upgrade configuration snapshot available for rollback.",
            )
        return snap

    def _build_rollback_plan(
        self,
        *,
        device: Device,
        snapshot: DeviceTemplateSnapshot,
        active: DeviceTemplateAssignment | None,
        current_sensors: list[Sensor],
        current_pc: DeviceProtocolConfig | None,
        current_caps: list[DeviceCapability],
    ) -> TemplateRollbackPreviewResponse:
        snap_data = snapshot.snapshot_data
        snap_ver_meta = snap_data.get("template_version") or {}
        snap_sensors = snap_data.get("sensors") or []
        snap_caps = snap_data.get("capabilities") or []
        snap_pc = (snap_data.get("protocol_config") or {}).get("config") or {}

        restore_ver = snapshot.template_version
        warnings: list[str] = []
        blocking_issues: list[str] = []
        preserved_props: list[ConfigurationDiffEntry] = []

        if not snap_data:
            blocking_issues.append("Snapshot payload is empty or unreadable.")

        cur_pc_dict = sanitize_protocol_config_dict(
            _parse_json_dict(current_pc.config_json if current_pc else None)
        )
        for label, val in (
            ("ip_address / host", cur_pc_dict.get("host") or device.ip_address),
            ("port", cur_pc_dict.get("port")),
            ("unit_id", _resolve_device_unit_id(cur_pc_dict, current_sensors, None)),
            ("serial_port", cur_pc_dict.get("serial_port")),
            ("endpoint_url", cur_pc_dict.get("endpoint_url")),
        ):
            if val is not None:
                preserved_props.append(
                    ConfigurationDiffEntry(
                        section="deployment",
                        field=label,
                        existing_value=val,
                        proposed_value=val,
                        classification=CHANGE_PRESERVE,
                        note="Device-specific connection setting preserved during rollback.",
                    )
                )
        cred_count = self._active_credential_count(device.id)
        preserved_props.append(
            ConfigurationDiffEntry(
                section="security",
                field="existing_credentials",
                existing_value=f"{cred_count} active",
                proposed_value=f"{cred_count} active",
                classification=CHANGE_PRESERVE,
                note="Credentials remain untouched by rollback.",
            )
        )

        snap_sensor_by_code = {str(s["code"]).strip().upper(): s for s in snap_sensors}
        cur_sensor_by_code = {s.code.strip().upper(): s for s in current_sensors}

        to_deactivate: list[RollbackSensorPlanEntry] = []
        to_reactivate: list[RollbackSensorPlanEntry] = []
        to_restore: list[RollbackSensorPlanEntry] = []
        preserved_manual: list[RollbackSensorPlanEntry] = []
        unchanged: list[RollbackSensorPlanEntry] = []

        for norm_code in sorted(set(snap_sensor_by_code.keys()) | set(cur_sensor_by_code.keys())):
            cur = cur_sensor_by_code.get(norm_code)
            snap_s = snap_sensor_by_code.get(norm_code)

            if snap_s is None and cur is not None:
                is_tpl = (cur.source or "MANUAL") == SENSOR_SOURCE_TEMPLATE
                if is_tpl and cur.is_active:
                    to_deactivate.append(
                        RollbackSensorPlanEntry(
                            code=cur.code,
                            name=cur.name,
                            sensor_id=cur.id,
                            source=cur.source or SENSOR_SOURCE_TEMPLATE,
                            action="DEACTIVATE",
                            current_is_active=True,
                            target_is_active=False,
                            has_historical_readings=cur.last_reading_at is not None,
                            note="Introduced after snapshot; safely deactivated without deleting telemetry.",
                        )
                    )
                elif not is_tpl:
                    preserved_manual.append(
                        RollbackSensorPlanEntry(
                            code=cur.code,
                            name=cur.name,
                            sensor_id=cur.id,
                            source=cur.source or "MANUAL",
                            action="PRESERVE",
                            current_is_active=bool(cur.is_active),
                            target_is_active=bool(cur.is_active),
                            has_historical_readings=cur.last_reading_at is not None,
                            note="Manual/custom sensor added after snapshot is preserved.",
                        )
                    )
            elif snap_s is not None and cur is not None:
                snap_active = bool(snap_s.get("is_active", True))
                cur_active = bool(cur.is_active)
                is_tpl_in_cur = (cur.source or "MANUAL") == SENSOR_SOURCE_TEMPLATE
                is_tpl_in_snap = str(snap_s.get("source") or "MANUAL") == SENSOR_SOURCE_TEMPLATE
                changes = _diff_sensor_dicts(_sensor_to_dict(cur), snap_s)

                if not is_tpl_in_cur and not is_tpl_in_snap:
                    preserved_manual.append(
                        RollbackSensorPlanEntry(
                            code=cur.code,
                            name=cur.name,
                            sensor_id=cur.id,
                            source=cur.source or "MANUAL",
                            action="PRESERVE",
                            current_is_active=cur_active,
                            target_is_active=cur_active,
                            has_historical_readings=cur.last_reading_at is not None,
                            note="Manual/custom sensor preserved.",
                        )
                    )
                elif not cur_active and snap_active:
                    to_reactivate.append(
                        RollbackSensorPlanEntry(
                            code=cur.code,
                            name=str(snap_s.get("name", cur.name)),
                            sensor_id=cur.id,
                            source=str(snap_s.get("source", SENSOR_SOURCE_TEMPLATE)),
                            action="REACTIVATE",
                            current_is_active=False,
                            target_is_active=True,
                            has_historical_readings=cur.last_reading_at is not None,
                            changed_fields=changes,
                            note="Deactivated sensor restored to ACTIVE with previous configuration.",
                        )
                    )
                elif cur_active and not snap_active and is_tpl_in_cur:
                    to_deactivate.append(
                        RollbackSensorPlanEntry(
                            code=cur.code,
                            name=cur.name,
                            sensor_id=cur.id,
                            source=cur.source or SENSOR_SOURCE_TEMPLATE,
                            action="DEACTIVATE",
                            current_is_active=True,
                            target_is_active=False,
                            has_historical_readings=cur.last_reading_at is not None,
                            note="Sensor was inactive at snapshot time; safely deactivated.",
                        )
                    )
                elif changes and is_tpl_in_cur:
                    to_restore.append(
                        RollbackSensorPlanEntry(
                            code=cur.code,
                            name=str(snap_s.get("name", cur.name)),
                            sensor_id=cur.id,
                            source=str(snap_s.get("source", SENSOR_SOURCE_TEMPLATE)),
                            action="RESTORE",
                            current_is_active=cur_active,
                            target_is_active=snap_active,
                            has_historical_readings=cur.last_reading_at is not None,
                            changed_fields=changes,
                            note="Template-managed sensor attributes restored to snapshot values.",
                        )
                    )
                else:
                    unchanged.append(
                        RollbackSensorPlanEntry(
                            code=cur.code,
                            name=cur.name,
                            sensor_id=cur.id,
                            source=cur.source or "MANUAL",
                            action="KEEP",
                            current_is_active=cur_active,
                            target_is_active=snap_active,
                            has_historical_readings=cur.last_reading_at is not None,
                        )
                    )

        # Capabilities delta (only template-sourced caps are toggled; manual caps stay intact)
        snap_cap_map = {str(c["capability_key"]).strip().upper(): c for c in snap_caps}
        caps_to_deactivate: list[str] = []
        caps_to_restore: list[str] = []
        for c in current_caps:
            key = c.capability_key.strip().upper()
            if key not in snap_cap_map:
                if (c.source or "").lower() == "template" and c.is_active:
                    caps_to_deactivate.append(key)
            elif not c.is_active and bool(snap_cap_map[key].get("is_active", True)):
                caps_to_restore.append(key)

        cur_active_count = sum(1 for s in current_sensors if s.is_active)
        restored_active_count = cur_active_count - len(to_deactivate) + len(to_reactivate)

        warnings.append(
            "Controlled rollback preserves historical telemetry, device identity, credentials, "
            "manual sensors, connection settings, assignment history, and audit history."
        )
        warnings.append(
            "Database configuration only: PC2 runtime synchronization is NOT performed."
        )

        already_at_snapshot = (
            active is not None
            and active.template_version_id == snapshot.template_version_id
            and len(to_deactivate) == 0
            and len(to_reactivate) == 0
            and len(to_restore) == 0
            and len(caps_to_deactivate) == 0
            and len(caps_to_restore) == 0
        )

        fp_payload = {
            "op": "ROLLBACK",
            "device_id": device.id,
            "snapshot_id": snapshot.id,
            "snapshot_hash": snapshot.snapshot_hash,
            "active_assignment_id": active.id if active else None,
            "active_version_id": active.template_version_id if active else None,
            "current_sensors": [
                {
                    "id": s.id,
                    "code": s.code,
                    "is_active": bool(s.is_active),
                    "status": s.status,
                    "source": s.source,
                    "data_type": s.data_type,
                    "unit": s.unit,
                    "calibration_scale": s.calibration_scale,
                    "calibration_offset": s.calibration_offset,
                    "register_mapping": s.register_mapping,
                }
                for s in sorted(current_sensors, key=lambda x: x.code)
            ],
            "current_caps": sorted(
                (c.capability_key, bool(c.is_active)) for c in current_caps
            ),
            "snap_pc_keys": sorted(snap_pc.keys()),
        }
        fingerprint = _sha256_hex(fp_payload)

        return TemplateRollbackPreviewResponse(
            configuration_fingerprint=fingerprint,
            can_rollback=len(blocking_issues) == 0,
            mutated=False,
            applied_to_runtime=False,
            already_at_snapshot=already_at_snapshot,
            device_id=device.id,
            device_code=device.code,
            device_name=device.name,
            snapshot_id=snapshot.id,
            snapshot_type=snapshot.snapshot_type,  # type: ignore[arg-type]
            snapshot_hash=snapshot.snapshot_hash,
            snapshot_created_at=snapshot.created_at,
            current_assignment_id=active.id if active else None,
            current_version_id=active.template_version_id if active else None,
            current_version_label=(
                active.template_version.version_label if active and active.template_version else None
            ),
            restore_version_id=snapshot.template_version_id,
            restore_version_number=int(
                snap_ver_meta.get("version_number") or restore_ver.version_number
            ),
            restore_version_label=str(
                snap_ver_meta.get("version_label") or restore_ver.version_label
            ),
            current_active_sensors=cur_active_count,
            restored_active_sensors=restored_active_count,
            sensors_to_deactivate=to_deactivate,
            sensors_to_reactivate=to_reactivate,
            sensors_to_restore=to_restore,
            sensors_preserved_manual=preserved_manual,
            sensors_unchanged=unchanged,
            preserved_properties=preserved_props,
            capabilities_to_deactivate=caps_to_deactivate,
            capabilities_to_restore=caps_to_restore,
            credentials_preserved=True,
            historical_telemetry_preserved=True,
            warnings=warnings,
            blocking_issues=blocking_issues,
        )

    # ======================================================================
    # F5: PUBLIC — Rollback preview (zero DB mutation)
    # ======================================================================

    def preview_rollback(
        self,
        device_id: str,
        payload: TemplateRollbackPreviewRequest,
        scope: AccessScope,
    ) -> TemplateRollbackPreviewResponse:
        require_template_read(scope)
        device = TenantGuard.device(self.db, device_id, scope)
        snapshot = self._resolve_snapshot(device.id, payload.snapshot_id)
        active = self.assignment_repo.get_active_for_device(device.id)
        current_sensors = list(
            self.db.scalars(select(Sensor).where(Sensor.device_id == device.id)).all()
        )
        current_pc = self.db.scalar(
            select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == device.id)
        )
        current_caps = list(
            self.db.scalars(
                select(DeviceCapability).where(DeviceCapability.device_id == device.id)
            ).all()
        )
        return self._build_rollback_plan(
            device=device,
            snapshot=snapshot,
            active=active,
            current_sensors=current_sensors,
            current_pc=current_pc,
            current_caps=current_caps,
        )

    # ======================================================================
    # F5: PUBLIC — Controlled rollback execution (atomic)
    # ======================================================================

    def apply_rollback(
        self,
        device_id: str,
        payload: TemplateRollbackApplyRequest,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[TemplateRollbackResultResponse, bool]:
        require_template_admin(scope)
        TenantGuard.device(self.db, device_id, scope)

        device = self._lock_device(device_id)
        gateway = self.db.get(Gateway, device.gateway_id)
        assert gateway is not None
        snapshot = self._resolve_snapshot(device.id, payload.snapshot_id, for_update=True)
        active = self.assignment_repo.get_active_for_device(device.id, for_update=True)
        restore_ver = self.version_repo.get_by_id(snapshot.template_version_id, for_update=True)
        assert restore_ver is not None
        template = self.template_repo.get_by_id(restore_ver.template_id, for_update=True)
        assert template is not None

        current_sensors = list(
            self.db.scalars(
                _apply_for_update(
                    select(Sensor).where(Sensor.device_id == device.id),
                    self.db,
                    True,
                )
            ).all()
        )
        current_pc = self.db.scalar(
            _apply_for_update(
                select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == device.id),
                self.db,
                True,
            )
        )
        current_caps = list(
            self.db.scalars(
                select(DeviceCapability).where(DeviceCapability.device_id == device.id)
            ).all()
        )

        plan = self._build_rollback_plan(
            device=device,
            snapshot=snapshot,
            active=active,
            current_sensors=current_sensors,
            current_pc=current_pc,
            current_caps=current_caps,
        )

        if plan.already_at_snapshot and active is not None:
            return (
                TemplateRollbackResultResponse(
                    device_id=device.id,
                    device_code=device.code,
                    device_name=device.name,
                    gateway_id=device.gateway_id,
                    project_id=gateway.project_id,
                    restored_snapshot_id=snapshot.id,
                    pre_rollback_snapshot_id=None,
                    previous_assignment_id=None,
                    assignment_id=active.id,
                    template_id=template.id,
                    template_code=template.code,
                    template_name=template.name,
                    from_version_id=active.template_version_id,
                    from_version_label=restore_ver.version_label,
                    restored_version_id=restore_ver.id,
                    restored_version_number=restore_ver.version_number,
                    restored_version_label=restore_ver.version_label,
                    assignment_status=active.status,
                    application_status=active.application_status,
                    assignment_source=active.assignment_source,
                    configuration_applied=True,
                    runtime_synchronized=False,
                    credentials_provisioned=self._active_credential_count(device.id) > 0,
                    idempotent_replay=True,
                    configuration_fingerprint=plan.configuration_fingerprint,
                    restored_at=active.applied_at or active.assigned_at,
                    restored_by=active.applied_by,
                    summary=TemplateRollbackSummary(
                        manual_sensors_preserved=len(plan.sensors_preserved_manual),
                    ),
                    warnings=["Idempotent replay: device already matches the selected snapshot."],
                ),
                False,
            )

        if payload.expected_fingerprint != plan.configuration_fingerprint:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Rollback preview fingerprint is stale because device state changed; re-run preview before rolling back.",
            )

        if not plan.can_rollback:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="; ".join(plan.blocking_issues) or "Rollback blocked.",
            )

        snap_data = snapshot.snapshot_data
        snap_sensor_by_code = {
            str(s["code"]).strip().upper(): s for s in (snap_data.get("sensors") or [])
        }
        cur_sensor_by_id = {s.id: s for s in current_sensors}
        now = utcnow()
        from_ver_id = active.template_version_id if active else None
        from_ver_label = (
            active.template_version.version_label if active and active.template_version else None
        )
        cur_ver_obj = (
            self.version_repo.get_by_id(from_ver_id) if from_ver_id else restore_ver
        ) or restore_ver

        try:
            # 1. Capture PRE_ROLLBACK snapshot so rollback itself is auditable & reversible
            pre_rb_snap = self._create_snapshot_in_tx(
                device=device,
                assignment=active,
                version=cur_ver_obj,
                template=cur_ver_obj.template or template,
                target_version_id=restore_ver.id,
                snapshot_type=SNAPSHOT_TYPE_PRE_ROLLBACK,
                reason=payload.reason or f"Pre-rollback snapshot before restoring v{restore_ver.version_label}",
                sensors=current_sensors,
                protocol_cfg=current_pc,
                capabilities=current_caps,
                actor_id=actor_id,
                actor_name=actor_name,
                ip_address=ip_address,
            )

            # 2. Deactivate upgrade-introduced template sensors (never delete!)
            deactivated_codes: list[str] = []
            for entry in plan.sensors_to_deactivate:
                if entry.sensor_id and entry.sensor_id in cur_sensor_by_id:
                    s = cur_sensor_by_id[entry.sensor_id]
                    s.is_active = False
                    s.status = "INACTIVE"
                    deactivated_codes.append(s.code)

            # 3. Reactivate & restore snapshot template sensors (never touch last_reading_at!)
            reactivated_codes: list[str] = []
            restored_codes: list[str] = []
            for entry in plan.sensors_to_reactivate + plan.sensors_to_restore:
                if not entry.sensor_id or entry.sensor_id not in cur_sensor_by_id:
                    continue
                s = cur_sensor_by_id[entry.sensor_id]
                snap_s = snap_sensor_by_code.get(s.code.strip().upper())
                if snap_s is None:
                    continue
                s.name = str(snap_s.get("name", s.name))
                s.sensor_type = str(snap_s.get("sensor_type", s.sensor_type))
                s.unit = snap_s.get("unit")
                s.data_type = str(snap_s.get("data_type", s.data_type))
                s.min_value = snap_s.get("min_value")
                s.max_value = snap_s.get("max_value")
                s.default_value = snap_s.get("default_value")
                s.sampling_interval = snap_s.get("sampling_interval")
                s.calibration_scale = float(snap_s.get("calibration_scale", 1.0))
                s.calibration_offset = float(snap_s.get("calibration_offset", 0.0))
                snap_rm = snap_s.get("register_mapping")
                s.register_mapping_json = json.dumps(snap_rm) if snap_rm is not None else None
                s.source = str(snap_s.get("source", SENSOR_SOURCE_TEMPLATE))
                s.template_version_id = snap_s.get("template_version_id")
                s.template_sensor_id = snap_s.get("template_sensor_id")
                s.status = str(snap_s.get("status", "ACTIVE"))
                s.is_active = bool(snap_s.get("is_active", True))
                if entry.action == "REACTIVATE":
                    reactivated_codes.append(s.code)
                else:
                    restored_codes.append(s.code)

            # 4. Restore non-deployment protocol defaults while keeping device connection settings
            protocol_restored = False
            snap_pc_block = snap_data.get("protocol_config") or {}
            snap_pc_cfg = sanitize_protocol_config_dict(snap_pc_block.get("config") or {})
            if current_pc is not None and snap_pc_cfg:
                cur_cfg = sanitize_protocol_config_dict(_parse_json_dict(current_pc.config_json))
                changed = False
                for k, v in snap_pc_cfg.items():
                    if k in _PRESERVED_DEPLOYMENT_PROTOCOL_KEYS and k in cur_cfg and cur_cfg[k] is not None:
                        continue
                    if cur_cfg.get(k) != v:
                        cur_cfg[k] = v
                        changed = True
                if changed:
                    current_pc.config_json = json.dumps(cur_cfg)
                    current_pc.last_validated_at = now
                    current_pc.last_validation_status = "TEMPLATE_ROLLED_BACK"
                    protocol_restored = True

            # 5. Toggle template-sourced capabilities cleanly (manual capabilities untouched)
            cap_by_key = {c.capability_key.strip().upper(): c for c in current_caps}
            for k in plan.capabilities_to_deactivate:
                if k in cap_by_key:
                    cap_by_key[k].is_active = False
            for k in plan.capabilities_to_restore:
                if k in cap_by_key:
                    cap_by_key[k].is_active = True

            summary = TemplateRollbackSummary(
                sensors_deactivated=len(deactivated_codes),
                sensors_reactivated=len(reactivated_codes),
                sensors_restored=len(restored_codes),
                manual_sensors_preserved=len(plan.sensors_preserved_manual),
                capabilities_deactivated=len(plan.capabilities_to_deactivate),
                capabilities_restored=len(plan.capabilities_to_restore),
                protocol_settings_restored=protocol_restored,
            )

            # 6. Close previous assignment & insert new ROLLBACK assignment
            previous_assignment_id = active.id if active else None
            if active is not None:
                active.status = ASSIGNMENT_STATUS_SUPERSEDED
                active.ended_at = now
                self.db.flush()

            new_assignment = DeviceTemplateAssignment(
                device_id=device.id,
                template_version_id=restore_ver.id,
                assigned_by=actor_id,
                assigned_at=now,
                assignment_source=ASSIGNMENT_SOURCE_ROLLBACK,
                status=ASSIGNMENT_STATUS_ACTIVE,
                ended_at=None,
                application_status=APPLICATION_STATUS_APPLIED,
                applied_at=now,
                applied_by=actor_id,
                configuration_fingerprint=plan.configuration_fingerprint,
                applied_summary_json=summary.model_dump_json(),
                idempotency_key=None,
                is_active=True,
            )
            self.assignment_repo.add(new_assignment)

            # Update snapshot restoration tracking
            snapshot.restored_at = now
            snapshot.restored_by = actor_id
            snapshot.restored_count = int(snapshot.restored_count or 0) + 1

            # 7. Audit trail
            base_details = {
                "project_id": gateway.project_id,
                "gateway_id": device.gateway_id,
                "device_id": device.id,
                "device_code": device.code,
                "template_id": template.id,
                "template_code": template.code,
                "restored_snapshot_id": snapshot.id,
                "pre_rollback_snapshot_id": pre_rb_snap.id,
                "from_version_id": from_ver_id,
                "from_version_label": from_ver_label,
                "restored_version_id": restore_ver.id,
                "restored_version_label": restore_ver.version_label,
                "configuration_fingerprint": plan.configuration_fingerprint,
                "runtime_synchronized": False,
            }
            if previous_assignment_id:
                record_template_audit(
                    self.db,
                    action=AUDIT_TEMPLATE_ASSIGNMENT_SUPERSEDED,
                    resource_type="device_template_assignment",
                    resource_id=previous_assignment_id,
                    user_id=actor_id,
                    user_name=actor_name,
                    ip_address=ip_address,
                    details={
                        **base_details,
                        "superseded_by_assignment_id": new_assignment.id,
                    },
                )
            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_ROLLBACK_APPLIED,
                resource_type="device_template_assignment",
                resource_id=new_assignment.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={**base_details, "summary": summary.model_dump()},
            )
            if deactivated_codes:
                record_template_audit(
                    self.db,
                    action=AUDIT_TEMPLATE_SENSOR_DEACTIVATED,
                    resource_type="device",
                    resource_id=device.id,
                    user_id=actor_id,
                    user_name=actor_name,
                    ip_address=ip_address,
                    details={**base_details, "sensor_codes": deactivated_codes},
                )
            if reactivated_codes:
                record_template_audit(
                    self.db,
                    action=AUDIT_TEMPLATE_SENSOR_REACTIVATED,
                    resource_type="device",
                    resource_id=device.id,
                    user_id=actor_id,
                    user_name=actor_name,
                    ip_address=ip_address,
                    details={**base_details, "sensor_codes": reactivated_codes},
                )

            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Concurrent rollback conflict; transaction rolled back cleanly.",
            ) from exc
        except Exception:
            self.db.rollback()
            raise

        return (
            TemplateRollbackResultResponse(
                device_id=device.id,
                device_code=device.code,
                device_name=device.name,
                gateway_id=device.gateway_id,
                project_id=gateway.project_id,
                restored_snapshot_id=snapshot.id,
                pre_rollback_snapshot_id=pre_rb_snap.id,
                previous_assignment_id=previous_assignment_id,
                assignment_id=new_assignment.id,
                template_id=template.id,
                template_code=template.code,
                template_name=template.name,
                from_version_id=from_ver_id,
                from_version_label=from_ver_label,
                restored_version_id=restore_ver.id,
                restored_version_number=restore_ver.version_number,
                restored_version_label=restore_ver.version_label,
                assignment_status=new_assignment.status,
                application_status=new_assignment.application_status,
                assignment_source=new_assignment.assignment_source,
                configuration_applied=True,
                runtime_synchronized=False,
                credentials_provisioned=self._active_credential_count(device.id) > 0,
                idempotent_replay=False,
                configuration_fingerprint=plan.configuration_fingerprint,
                restored_at=new_assignment.applied_at or now,
                restored_by=new_assignment.applied_by,
                summary=summary,
                warnings=plan.warnings,
            ),
            True,
        )

    # ======================================================================
    # F3: PUBLIC — List configuration snapshots for a device
    # ======================================================================

    def list_snapshots(
        self,
        device_id: str,
        scope: AccessScope,
        *,
        page: int = 1,
        page_size: int = 20,
        snapshot_type: str | None = None,
    ) -> TemplateSnapshotListResponse:
        require_template_read(scope)
        TenantGuard.device(self.db, device_id, scope)
        rows, total = self.snapshot_repo.list_for_device(
            device_id,
            page=page,
            page_size=page_size,
            snapshot_type=snapshot_type,
        )
        items: list[TemplateSnapshotSummary] = []
        for snap in rows:
            data = snap.snapshot_data
            sensors = data.get("sensors") or []
            caps = data.get("capabilities") or []
            auth_summary = data.get("auth_summary") or {}
            ver = snap.template_version
            tpl = ver.template
            target_ver = snap.target_template_version
            items.append(
                TemplateSnapshotSummary(
                    id=snap.id,
                    device_id=snap.device_id,
                    assignment_id=snap.assignment_id,
                    snapshot_type=snap.snapshot_type,  # type: ignore[arg-type]
                    snapshot_reason=snap.snapshot_reason,
                    snapshot_hash=snap.snapshot_hash,
                    template_id=tpl.id,
                    template_code=tpl.code,
                    template_name=tpl.name,
                    template_version_id=ver.id,
                    version_number=ver.version_number,
                    version_label=ver.version_label,
                    target_template_version_id=snap.target_template_version_id,
                    target_version_label=target_ver.version_label if target_ver else None,
                    sensor_count=len(sensors),
                    active_sensor_count=sum(1 for s in sensors if s.get("is_active", True)),
                    manual_sensor_count=sum(
                        1 for s in sensors if str(s.get("source") or "MANUAL") != SENSOR_SOURCE_TEMPLATE
                    ),
                    capability_count=len(caps),
                    active_credential_count=int(auth_summary.get("active_key_count", 0)),
                    created_by=snap.created_by,
                    created_by_name=_user_label(snap.creator),
                    created_at=snap.created_at,
                    restored_at=snap.restored_at,
                    restored_by=snap.restored_by,
                    restored_by_name=_user_label(snap.restorer),
                    restored_count=int(snap.restored_count or 0),
                    can_rollback=bool(data),
                )
            )
        return TemplateSnapshotListResponse(
            device_id=device_id,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=ceil(total / page_size) if total else 1,
            items=items,
        )
