"""
app/modules/device_templates/services/inheritance_engine.py

Reusable, deterministic configuration inheritance engine for Phase 5A.3.2-E.

Powers BOTH:
  - Creating a new device from a published template version
  - Applying a published template version to an existing device

Key guarantees:
  - Authoritative server-side resolution (never trusts client sensor definitions).
  - Non-destructive default policy (preserves existing custom sensors, credentials,
    runtime state, enrollment status, and historical telemetry).
  - Deterministic SHA-256 configuration fingerprint for stale-preview detection.
  - Single atomic DB transaction for device + sensors + protocol defaults +
    capabilities + assignment tracking + audit logs.
  - No automatic credential issuance, no automatic device activation, and no
    runtime push/polling/PC2 synchronization.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope
from app.core.tenant_guard import TenantGuard
from app.modules.device_templates.constants import (
    APPLICATION_STATUS_APPLIED,
    APPLICATION_STATUS_ASSIGNED_ONLY,
    ASSIGNMENT_STATUS_ACTIVE,
    AUDIT_DEVICE_CREATED_FROM_TEMPLATE,
    AUDIT_TEMPLATE_CAPABILITIES_APPLIED,
    AUDIT_TEMPLATE_CONFIGURATION_APPLIED,
    AUDIT_TEMPLATE_PROTOCOL_DEFAULTS_APPLIED,
    AUDIT_TEMPLATE_SENSORS_INSTANTIATED,
    CHANGE_BLOCKED,
    CHANGE_CONFLICT,
    CHANGE_CREATE,
    CHANGE_PRESERVE,
    CHANGE_REVIEW,
    CHANGE_UNCHANGED,
    DEPLOYMENT_SEPARATED_FIELDS,
    SENSOR_SOURCE_TEMPLATE,
    TEMPLATE_STATUS_ARCHIVED,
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
from app.modules.device_templates.schemas.inheritance import (
    CapabilityPlanEntry,
    ConfigurationDiffEntry,
    DeploymentConfigInput,
    DeviceFromTemplateCreateRequest,
    DeviceFromTemplatePreviewRequest,
    DeviceTemplateConfigurationResponse,
    ExistingDeviceTemplateApplyRequest,
    InheritanceConflict,
    SensorPlanEntry,
    TemplateApplyResultResponse,
    TemplateApplySummary,
    TemplateInheritancePlanResponse,
)
from app.modules.device_templates.services.common import (
    assignment_to_response,
    record_template_audit,
    require_template_admin,
    require_template_read,
    utcnow,
)
from app.modules.device_templates.validators.protocol import (
    validate_modbus_register_mapping,
    validate_register_overlaps,
)
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_capability import DeviceCapability
from app.modules.devices.models.device_credential import DeviceCredential
from app.modules.devices.models.device_protocol_config import DeviceProtocolConfig
from app.modules.devices.schemas.protocol_config import sanitize_protocol_config_dict
from app.modules.gateways.models.gateway import Gateway
from app.modules.licensing.features import LicenseFeature
from app.modules.licensing.services.license_policy import license_policy
from app.modules.licensing.services.license_usage import license_usage
from app.modules.sensors.models.sensor import Sensor

_INDUSTRIAL_PROTOCOLS: frozenset[str] = frozenset({"MODBUS_TCP", "MODBUS_RTU", "OPC_UA"})
_MODBUS_PROTOCOLS: frozenset[str] = frozenset({"MODBUS_TCP", "MODBUS_RTU"})
_PRIVILEGED_CAPABILITIES: frozenset[str] = frozenset(
    {"REMOTE_COMMANDS", "FACTORY_RESET", "RELAY_SET", "SSH_EXEC", "FIRMWARE_UPDATE"}
)
_SUPPORTED_GATEWAY_TRANSPORTS: frozenset[str] = frozenset({"MQTT", "HTTP", "COAP", "WEBSOCKET"})


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _compute_fingerprint(snapshot: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(snapshot).encode("utf-8")).hexdigest()


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def _capability_spec(cap: Any) -> tuple[str, str, str, bool]:
    if isinstance(cap, str):
        key = cap.strip().upper()
        return key, key.replace("_", " ").title(), "template", True
    if isinstance(cap, dict):
        key = str(cap.get("key", "")).strip().upper()
        display = str(cap.get("display_name") or key.replace("_", " ").title()).strip()
        category = str(cap.get("category") or "template").strip()
        required = bool(cap.get("required", True))
        return key, display, category, required
    return "", "", "template", True


def _sensor_orm_to_plan_entry(
    sensor: Sensor,
    *,
    classification: str,
    differences: list[str] | None = None,
) -> SensorPlanEntry:
    return SensorPlanEntry(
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
        is_required=True,
        display_order=0,
        classification=classification,  # type: ignore[arg-type]
        existing_sensor_id=sensor.id,
        template_sensor_id=sensor.template_sensor_id,
        source=sensor.source or "MANUAL",
        is_active=bool(sensor.is_active),
        status=sensor.status,
        last_reading_at=sensor.last_reading_at,
        differences=differences or [],
    )


def _compare_sensor_with_template(
    existing: Sensor,
    tpl_sensor: DeviceTemplateSensor,
    resolved_mapping: dict[str, Any] | None,
) -> tuple[list[str], list[InheritanceConflict]]:
    diffs: list[str] = []
    conflicts: list[InheritanceConflict] = []

    if (existing.data_type or "").lower() != (tpl_sensor.data_type or "").lower():
        diffs.append("data_type")
        conflicts.append(
            InheritanceConflict(
                code="SENSOR_DATA_TYPE_MISMATCH",
                severity="BLOCKING",
                classification=CHANGE_CONFLICT,
                field=f"sensors.{tpl_sensor.code}.data_type",
                existing_value=existing.data_type,
                proposed_value=tpl_sensor.data_type,
                message=(
                    f"Existing sensor '{tpl_sensor.code}' uses data_type '{existing.data_type}', "
                    f"which conflicts with template '{tpl_sensor.data_type}'."
                ),
                resolution="Align the existing sensor data type or choose a compatible template version.",
            )
        )

    if (existing.unit or "") != (tpl_sensor.unit or ""):
        diffs.append("unit")
        conflicts.append(
            InheritanceConflict(
                code="SENSOR_UNIT_MISMATCH",
                severity="WARNING",
                classification=CHANGE_REVIEW,
                field=f"sensors.{tpl_sensor.code}.unit",
                existing_value=existing.unit,
                proposed_value=tpl_sensor.unit,
                message=(
                    f"Existing sensor '{tpl_sensor.code}' unit '{existing.unit}' differs from "
                    f"template unit '{tpl_sensor.unit}'. Existing sensor is preserved."
                ),
                resolution="Review unit consistency manually before relying on dashboard aggregations.",
            )
        )

    if (
        existing.calibration_scale != tpl_sensor.calibration_scale
        or existing.calibration_offset != tpl_sensor.calibration_offset
    ):
        diffs.append("calibration")
        conflicts.append(
            InheritanceConflict(
                code="SENSOR_CALIBRATION_DIFF",
                severity="WARNING",
                classification=CHANGE_REVIEW,
                field=f"sensors.{tpl_sensor.code}.calibration",
                existing_value={
                    "scale": existing.calibration_scale,
                    "offset": existing.calibration_offset,
                },
                proposed_value={
                    "scale": tpl_sensor.calibration_scale,
                    "offset": tpl_sensor.calibration_offset,
                },
                message=(
                    f"Existing sensor '{tpl_sensor.code}' has different calibration factors. "
                    "Existing calibration is preserved."
                ),
                resolution="Verify calibration factors manually if migrating from a legacy device.",
            )
        )

    existing_rm = existing.register_mapping
    if resolved_mapping is not None and existing_rm is not None:
        comparable_keys = (
            "function_code",
            "register_address",
            "register_offset",
            "register_count",
            "data_type",
            "word_order",
            "byte_order",
        )
        for key in comparable_keys:
            if existing_rm.get(key) != resolved_mapping.get(key):
                diffs.append(f"register_mapping.{key}")
        if any(d.startswith("register_mapping.") for d in diffs):
            conflicts.append(
                InheritanceConflict(
                    code="SENSOR_REGISTER_MISMATCH",
                    severity="BLOCKING",
                    classification=CHANGE_CONFLICT,
                    field=f"sensors.{tpl_sensor.code}.register_mapping",
                    existing_value=existing_rm,
                    proposed_value=resolved_mapping,
                    message=(
                        f"Existing sensor '{tpl_sensor.code}' has an incompatible Modbus register "
                        "mapping compared with the template."
                    ),
                    resolution="Reconcile the device's existing register mapping before applying the template.",
                )
            )
    elif resolved_mapping is not None and existing_rm is None:
        diffs.append("register_mapping")
        conflicts.append(
            InheritanceConflict(
                code="SENSOR_MISSING_REGISTER_MAPPING",
                severity="WARNING",
                classification=CHANGE_REVIEW,
                field=f"sensors.{tpl_sensor.code}.register_mapping",
                existing_value=None,
                proposed_value=resolved_mapping,
                message=(
                    f"Existing sensor '{tpl_sensor.code}' has no register mapping; existing sensor "
                    "is preserved untouched without overwriting."
                ),
                resolution="Add the register mapping manually via the device connectivity screen if needed.",
            )
        )

    return diffs, conflicts


class TemplateInheritanceEngine:
    def __init__(self, db: Session):
        self.db = db
        self.template_repo = DeviceTemplateRepository(db)
        self.version_repo = DeviceTemplateVersionRepository(db)
        self.sensor_repo = DeviceTemplateSensorRepository(db)
        self.assignment_repo = DeviceTemplateAssignmentRepository(db)

    def _has_credentials(self, device_id: str) -> bool:
        count = self.db.scalar(
            select(func.count())
            .select_from(DeviceCredential)
            .where(
                DeviceCredential.device_id == device_id,
                DeviceCredential.is_active == True,  # noqa: E712
                DeviceCredential.revoked_at.is_(None),
            )
        )
        return int(count or 0) > 0

    def _lock_device(self, device_id: str) -> Device:
        stmt = _apply_for_update(select(Device).where(Device.id == device_id), self.db, True)
        device = self.db.scalar(stmt)
        if device is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Resource not found.",
            )
        return device

    def _build_plan(
        self,
        *,
        mode: str,
        gateway: Gateway,
        template: DeviceTemplate,
        version: DeviceTemplateVersion,
        tpl_sensors: list[DeviceTemplateSensor],
        device: Device | None,
        device_code: str,
        device_name: str,
        deployment: DeploymentConfigInput,
        existing_sensors: list[Sensor],
        existing_protocol_cfg: DeviceProtocolConfig | None,
        existing_capabilities: list[DeviceCapability],
        active_assignment: DeviceTemplateAssignment | None,
    ) -> TemplateInheritancePlanResponse:
        conflicts: list[InheritanceConflict] = []
        warnings: list[str] = []
        missing_deployment: list[str] = []
        config_diffs: list[ConfigurationDiffEntry] = []

        # ── 1. Lifecycle, project & protocol gates ───────────────────────────
        if gateway.project_id != template.project_id:
            conflicts.append(
                InheritanceConflict(
                    code="CROSS_PROJECT_ASSIGNMENT",
                    severity="BLOCKING",
                    classification=CHANGE_BLOCKED,
                    field="project_id",
                    existing_value=gateway.project_id,
                    proposed_value=template.project_id,
                    message="Device gateway and template version belong to different projects.",
                    resolution="Select a template version belonging to the same project as the gateway.",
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
                    message="Archived templates cannot be applied or used for new devices.",
                    resolution="Duplicate the template or select an active published template.",
                )
            )

        if version.status != TEMPLATE_VERSION_STATUS_PUBLISHED:
            conflicts.append(
                InheritanceConflict(
                    code="VERSION_NOT_PUBLISHED",
                    severity="BLOCKING",
                    classification=CHANGE_BLOCKED,
                    field="template_version.status",
                    existing_value=version.status,
                    proposed_value=TEMPLATE_VERSION_STATUS_PUBLISHED,
                    message=(
                        f"Only PUBLISHED template versions can be applied "
                        f"(current status: '{version.status}')."
                    ),
                    resolution="Publish the draft version or choose a published version.",
                )
            )

        ver_proto = (version.connectivity_protocol or "").upper()
        dev_proto = (
            (device.connectivity_protocol or "").upper() if device is not None else ver_proto
        )
        if device is not None and dev_proto != ver_proto:
            conflicts.append(
                InheritanceConflict(
                    code="PROTOCOL_MISMATCH",
                    severity="BLOCKING",
                    classification=CHANGE_BLOCKED,
                    field="connectivity_protocol",
                    existing_value=dev_proto,
                    proposed_value=ver_proto,
                    message=(
                        f"Device protocol '{dev_proto}' is incompatible with template protocol "
                        f"'{ver_proto}'."
                    ),
                    resolution="Choose a template matching the device's connectivity protocol.",
                )
            )

        # Uplink compatibility check
        existing_uplink = (
            deployment.gateway_transport_protocol
            or (device.gateway_transport_protocol if device else None)
            or version.gateway_transport_protocol
        )
        if (
            version.gateway_transport_protocol
            and deployment.gateway_transport_protocol
            and deployment.gateway_transport_protocol.upper()
            != version.gateway_transport_protocol.upper()
        ):
            conflicts.append(
                InheritanceConflict(
                    code="GATEWAY_UPLINK_INCOMPATIBLE",
                    severity="BLOCKING",
                    classification=CHANGE_CONFLICT,
                    field="gateway_transport_protocol",
                    existing_value=deployment.gateway_transport_protocol,
                    proposed_value=version.gateway_transport_protocol,
                    message=(
                        f"Requested gateway transport '{deployment.gateway_transport_protocol}' "
                        f"conflicts with template uplink '{version.gateway_transport_protocol}'."
                    ),
                    resolution="Use the template's gateway transport protocol or select a matching template.",
                )
            )
        elif existing_uplink and existing_uplink.upper() not in _SUPPORTED_GATEWAY_TRANSPORTS:
            conflicts.append(
                InheritanceConflict(
                    code="GATEWAY_UPLINK_UNSUPPORTED",
                    severity="BLOCKING",
                    classification=CHANGE_BLOCKED,
                    field="gateway_transport_protocol",
                    existing_value=existing_uplink,
                    proposed_value=version.gateway_transport_protocol,
                    message=f"Unsupported gateway transport protocol '{existing_uplink}'.",
                    resolution="Select MQTT, HTTP, COAP, or WEBSOCKET.",
                )
            )

        # Active applied assignment for a different version -> reserved for Phase F
        if (
            active_assignment is not None
            and active_assignment.template_version_id != version.id
            and active_assignment.application_status == APPLICATION_STATUS_APPLIED
        ):
            conflicts.append(
                InheritanceConflict(
                    code="ACTIVE_APPLIED_VERSION_EXISTS",
                    severity="BLOCKING",
                    classification=CHANGE_BLOCKED,
                    field="template_version_id",
                    existing_value=active_assignment.template_version_id,
                    proposed_value=version.id,
                    message=(
                        "Device already has an APPLIED template configuration for a different "
                        "version. Automatic version migration/upgrade is reserved for Phase F."
                    ),
                    resolution="Wait for Phase F upgrade workflow or inspect the current applied version.",
                )
            )

        # New device duplicate code check
        if mode == "NEW_DEVICE":
            code_clean = device_code.strip().upper()
            existing_code = self.db.scalar(
                select(Device.id).where(
                    Device.gateway_id == gateway.id,
                    Device.code == code_clean,
                )
            )
            if existing_code is not None:
                conflicts.append(
                    InheritanceConflict(
                        code="DEVICE_CODE_TAKEN",
                        severity="BLOCKING",
                        classification=CHANGE_CONFLICT,
                        field="code",
                        existing_value=code_clean,
                        proposed_value=code_clean,
                        message=f"Device code '{code_clean}' already exists under this gateway.",
                        resolution="Choose a unique device code within the selected gateway.",
                    )
                )

        # ── 2. Resolve deployment-specific properties (NO silent unit_id=1!) ─
        existing_pc_dict = sanitize_protocol_config_dict(
            _parse_json_dict(existing_protocol_cfg.config_json if existing_protocol_cfg else None)
        )
        effective_host = (
            deployment.host
            or deployment.ip_address
            or existing_pc_dict.get("host")
            or (device.ip_address if device else None)
        )
        effective_unit_id = deployment.unit_id or existing_pc_dict.get("unit_id")

        if ver_proto == "MODBUS_TCP":
            if not effective_host:
                missing_deployment.append("host")
                conflicts.append(
                    InheritanceConflict(
                        code="MISSING_MODBUS_HOST",
                        severity="BLOCKING",
                        classification=CHANGE_BLOCKED,
                        field="deployment.host",
                        existing_value=None,
                        proposed_value=None,
                        message=(
                            "Modbus TCP equipment IP/host is required as a deployment-specific "
                            "property (templates intentionally do not store IP addresses)."
                        ),
                        resolution="Provide the equipment IP/hostname in deployment.host or deployment.ip_address.",
                    )
                )
            if effective_unit_id is None:
                missing_deployment.append("unit_id")
                conflicts.append(
                    InheritanceConflict(
                        code="MISSING_MODBUS_UNIT_ID",
                        severity="BLOCKING",
                        classification=CHANGE_BLOCKED,
                        field="deployment.unit_id",
                        existing_value=None,
                        proposed_value=None,
                        message=(
                            "Actual Modbus equipment unit_id is required. Template compatibility "
                            "defaults (unit_id=1) are never silently assumed as the real equipment address."
                        ),
                        resolution="Specify deployment.unit_id (1–247) explicitly before applying.",
                    )
                )
        elif ver_proto == "MODBUS_RTU":
            if not (deployment.serial_port or existing_pc_dict.get("serial_port")):
                missing_deployment.append("serial_port")
                conflicts.append(
                    InheritanceConflict(
                        code="MISSING_SERIAL_PORT",
                        severity="BLOCKING",
                        classification=CHANGE_BLOCKED,
                        field="deployment.serial_port",
                        message="Serial device path is required for MODBUS_RTU deployment.",
                        resolution="Specify deployment.serial_port.",
                    )
                )
            if effective_unit_id is None:
                missing_deployment.append("unit_id")
                conflicts.append(
                    InheritanceConflict(
                        code="MISSING_MODBUS_UNIT_ID",
                        severity="BLOCKING",
                        classification=CHANGE_BLOCKED,
                        field="deployment.unit_id",
                        message="Actual Modbus slave unit_id is required for MODBUS_RTU deployment.",
                        resolution="Specify deployment.unit_id (1–247).",
                    )
                )
        elif ver_proto == "OPC_UA":
            if not (deployment.endpoint_url or existing_pc_dict.get("endpoint_url")):
                missing_deployment.append("endpoint_url")
                conflicts.append(
                    InheritanceConflict(
                        code="MISSING_OPCUA_ENDPOINT",
                        severity="BLOCKING",
                        classification=CHANGE_BLOCKED,
                        field="deployment.endpoint_url",
                        message="OPC UA endpoint_url is required as a deployment-specific property.",
                        resolution="Specify deployment.endpoint_url starting with opc.tcp://.",
                    )
                )

        if ver_proto in {"MODBUS_RTU", "OPC_UA"}:
            warnings.append(
                f"Protocol '{ver_proto}' is schema-supported only; runtime polling is not activated."
            )

        # ── 3. Build inherited reusable protocol defaults ────────────────────
        tpl_pc = dict(version.protocol_config or {})
        effective_port = deployment.port or existing_pc_dict.get("port") or tpl_pc.get("port")
        protocol_defaults: dict[str, Any] = {}
        if ver_proto == "MODBUS_TCP":
            protocol_defaults = {
                "port": int(effective_port or 502),
                "function_code": int(tpl_pc.get("function_code", 3)),
                "polling_interval_sec": int(
                    deployment.polling_interval_sec
                    or existing_pc_dict.get("polling_interval_sec")
                    or tpl_pc.get("polling_interval_sec", 5)
                ),
                "timeout_ms": int(
                    deployment.timeout_ms
                    or existing_pc_dict.get("timeout_ms")
                    or tpl_pc.get("timeout_ms", 2000)
                ),
                "retries": int(
                    deployment.retries
                    if deployment.retries is not None
                    else (
                        existing_pc_dict["retries"]
                        if "retries" in existing_pc_dict
                        else tpl_pc.get("retries", 2)
                    )
                ),
                "uplink_protocol": existing_uplink or "MQTT",
            }
            if effective_host:
                protocol_defaults["host"] = str(effective_host).strip()
            if effective_unit_id is not None:
                protocol_defaults["unit_id"] = int(effective_unit_id)
        elif ver_proto == "MODBUS_RTU":
            protocol_defaults = {
                "baud_rate": int(tpl_pc.get("baud_rate", 9600)),
                "parity": tpl_pc.get("parity", "N"),
                "stop_bits": int(tpl_pc.get("stop_bits", 1)),
                "data_bits": int(tpl_pc.get("data_bits", 8)),
                "polling_interval_sec": int(
                    deployment.polling_interval_sec or tpl_pc.get("polling_interval_sec", 5)
                ),
            }
            if deployment.serial_port or existing_pc_dict.get("serial_port"):
                protocol_defaults["serial_port"] = (
                    deployment.serial_port or existing_pc_dict.get("serial_port")
                )
            if effective_unit_id is not None:
                protocol_defaults["slave_id"] = int(effective_unit_id)
        elif ver_proto == "OPC_UA":
            protocol_defaults = {
                "security_policy": tpl_pc.get("security_policy", "None"),
                "security_mode": tpl_pc.get("security_mode", "None"),
                "auth_type": tpl_pc.get("auth_type", "anonymous"),
                "polling_interval_sec": int(
                    deployment.polling_interval_sec or tpl_pc.get("polling_interval_sec", 5)
                ),
            }
            if deployment.endpoint_url or existing_pc_dict.get("endpoint_url"):
                protocol_defaults["endpoint_url"] = (
                    deployment.endpoint_url or existing_pc_dict.get("endpoint_url")
                )
        else:
            # Copy non-secret reusable defaults for MQTT/HTTP/COAP/WEBSOCKET
            protocol_defaults = sanitize_protocol_config_dict(dict(tpl_pc))

        for k, proposed_val in protocol_defaults.items():
            old_val = existing_pc_dict.get(k)
            if old_val == proposed_val:
                cls_tag = CHANGE_UNCHANGED
            elif old_val is None:
                cls_tag = CHANGE_CREATE
            else:
                cls_tag = CHANGE_PRESERVE
            config_diffs.append(
                ConfigurationDiffEntry(
                    section="protocol",
                    field=k,
                    existing_value=old_val,
                    proposed_value=proposed_val,
                    classification=cls_tag,  # type: ignore[arg-type]
                    note=(
                        "Existing device deployment setting preserved."
                        if cls_tag == CHANGE_PRESERVE
                        else None
                    ),
                )
            )

        # ── 4. Sensor instantiation plan & register overlap detection ────────
        existing_by_code = {s.code.strip().upper(): s for s in existing_sensors}
        sensors_to_create: list[SensorPlanEntry] = []
        sensors_unchanged: list[SensorPlanEntry] = []
        matched_codes: set[str] = set()
        overlap_entries: list[tuple[str, dict[str, Any] | None]] = []

        for ts in sorted(tpl_sensors, key=lambda x: (x.display_order, x.code)):
            norm_code = ts.code.strip().upper()
            resolved_rm: dict[str, Any] | None = None
            if ts.register_mapping is not None:
                raw_rm = dict(ts.register_mapping)
                if ver_proto in _MODBUS_PROTOCOLS and effective_unit_id is not None:
                    # Override template compatibility default with explicit deployment unit_id.
                    raw_rm["unit_id"] = int(effective_unit_id)
                try:
                    resolved_rm = validate_modbus_register_mapping(
                        raw_rm,
                        version_protocol=ver_proto,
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
                            resolution="Fix the register mapping in a new draft template version.",
                        )
                    )
                    resolved_rm = raw_rm

            existing = existing_by_code.get(norm_code)
            if existing is not None:
                matched_codes.add(norm_code)
                diffs, sensor_conflicts = _compare_sensor_with_template(existing, ts, resolved_rm)
                conflicts.extend(sensor_conflicts)
                has_blocking = any(c.severity == "BLOCKING" for c in sensor_conflicts)
                sensors_unchanged.append(
                    _sensor_orm_to_plan_entry(
                        existing,
                        classification=CHANGE_CONFLICT if has_blocking else (CHANGE_REVIEW if diffs else CHANGE_UNCHANGED),
                        differences=diffs,
                    )
                )
                overlap_entries.append((existing.code, existing.register_mapping))
            else:
                sensors_to_create.append(
                    SensorPlanEntry(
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
                        classification=CHANGE_CREATE,
                        template_sensor_id=ts.id,
                        source=SENSOR_SOURCE_TEMPLATE,
                    )
                )
                overlap_entries.append((ts.code, resolved_rm))

        existing_custom_sensors: list[SensorPlanEntry] = []
        for s in existing_sensors:
            norm_code = s.code.strip().upper()
            if norm_code not in matched_codes:
                existing_custom_sensors.append(
                    _sensor_orm_to_plan_entry(s, classification=CHANGE_PRESERVE)
                )
                overlap_entries.append((s.code, s.register_mapping))

        # Check register overlaps across BOTH existing and proposed sensors
        if ver_proto in _MODBUS_PROTOCOLS and overlap_entries:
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
                        resolution="Resolve overlapping Modbus register addresses before applying.",
                    )
                )

        # ── 5. Capability inheritance plan ───────────────────────────────────
        existing_cap_keys = {c.capability_key.strip().upper(): c for c in existing_capabilities}
        capabilities_plan: list[CapabilityPlanEntry] = []
        seen_cap_keys: set[str] = set()

        for raw_cap in version.capabilities:
            key, display_name, category, _req = _capability_spec(raw_cap)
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
                        note="Already declared on device.",
                    )
                )
            else:
                note = None
                if key in _PRIVILEGED_CAPABILITIES:
                    note = (
                        "Declared from template metadata only; does not automatically grant "
                        "remote control permissions or command authorization."
                    )
                    warnings.append(
                        f"Capability '{key}' will be recorded without granting privileged command permissions."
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
                        note="Existing device-specific capability preserved.",
                    )
                )

        if not tpl_sensors:
            warnings.append("Template version defines no sensors.")
        warnings.append(
            "Database configuration only: PC2 runtime synchronization, credential issuance, "
            "and device activation are NOT performed by this operation."
        )

        # ── 6. Deterministic fingerprint for stale-preview detection ─────────
        fingerprint_payload = {
            "mode": mode,
            "gateway_id": gateway.id,
            "project_id": gateway.project_id,
            "device_id": device.id if device else None,
            "device_code": device_code.strip().upper(),
            "device_protocol": dev_proto,
            "template_id": template.id,
            "template_status": template.status,
            "version_id": version.id,
            "version_number": version.version_number,
            "version_status": version.status,
            "template_sensors": [
                {
                    "id": ts.id,
                    "code": ts.code,
                    "data_type": ts.data_type,
                    "unit": ts.unit,
                    "calibration_scale": ts.calibration_scale,
                    "calibration_offset": ts.calibration_offset,
                    "register_mapping": ts.register_mapping,
                }
                for ts in sorted(tpl_sensors, key=lambda x: x.code)
            ],
            "existing_sensors": [
                {
                    "id": s.id,
                    "code": s.code,
                    "data_type": s.data_type,
                    "unit": s.unit,
                    "calibration_scale": s.calibration_scale,
                    "calibration_offset": s.calibration_offset,
                    "register_mapping": s.register_mapping,
                }
                for s in sorted(existing_sensors, key=lambda x: x.code)
            ],
            "existing_protocol_config": existing_pc_dict,
            "existing_capabilities": sorted(existing_cap_keys.keys()),
            "active_assignment_id": active_assignment.id if active_assignment else None,
            "active_assignment_version_id": (
                active_assignment.template_version_id if active_assignment else None
            ),
            "active_assignment_app_status": (
                active_assignment.application_status if active_assignment else None
            ),
            "deployment": {
                "host": effective_host,
                "port": int(effective_port) if effective_port else None,
                "unit_id": int(effective_unit_id) if effective_unit_id is not None else None,
                "serial_port": deployment.serial_port or existing_pc_dict.get("serial_port"),
                "endpoint_url": deployment.endpoint_url or existing_pc_dict.get("endpoint_url"),
                "gateway_transport_protocol": existing_uplink,
                "polling_interval_sec": protocol_defaults.get("polling_interval_sec"),
                "timeout_ms": protocol_defaults.get("timeout_ms"),
                "retries": protocol_defaults.get("retries"),
            },
        }
        fingerprint = _compute_fingerprint(fingerprint_payload)

        blocking_issues = [c.message for c in conflicts if c.severity == "BLOCKING"]
        can_apply = len(blocking_issues) == 0

        return TemplateInheritancePlanResponse(
            mode=mode,  # type: ignore[arg-type]
            configuration_fingerprint=fingerprint,
            can_apply=can_apply,
            mutated=False,
            applied_to_runtime=False,
            template_id=template.id,
            template_code=template.code,
            template_name=template.name,
            template_status=template.status,
            template_version_id=version.id,
            version_number=version.version_number,
            version_label=version.version_label,
            version_status=version.status,
            project_id=gateway.project_id,
            gateway_id=gateway.id,
            device_id=device.id if device else None,
            device_code=device_code.strip().upper(),
            device_name=device_name,
            device_protocol=dev_proto,
            existing_assignment_id=active_assignment.id if active_assignment else None,
            existing_assignment_version_id=(
                active_assignment.template_version_id if active_assignment else None
            ),
            existing_application_status=(
                active_assignment.application_status if active_assignment else None
            ),
            sensors_to_create=sensors_to_create,
            sensors_unchanged=sensors_unchanged,
            existing_custom_sensors=existing_custom_sensors,
            protocol_defaults=protocol_defaults,
            capabilities_plan=capabilities_plan,
            configuration_diffs=config_diffs,
            missing_deployment_fields=missing_deployment,
            warnings=warnings,
            conflicts=conflicts,
            blocking_issues=blocking_issues,
            deployment_separated_fields=list(DEPLOYMENT_SEPARATED_FIELDS),
        )

    # ======================================================================
    # PUBLIC: Preview new device creation from template
    # ======================================================================

    def preview_new_device(
        self,
        payload: DeviceFromTemplatePreviewRequest,
        scope: AccessScope,
    ) -> TemplateInheritancePlanResponse:
        require_template_read(scope)
        gateway = TenantGuard.gateway(self.db, payload.gateway_id, scope)
        version = TenantGuard.device_template_version(
            self.db,
            payload.template_version_id,
            scope,
        )
        template = self.template_repo.get_by_id(version.template_id)
        assert template is not None
        tpl_sensors = self.sensor_repo.list_by_version(version.id)

        return self._build_plan(
            mode="NEW_DEVICE",
            gateway=gateway,
            template=template,
            version=version,
            tpl_sensors=tpl_sensors,
            device=None,
            device_code=payload.code,
            device_name=payload.name,
            deployment=payload.deployment,
            existing_sensors=[],
            existing_protocol_cfg=None,
            existing_capabilities=[],
            active_assignment=None,
        )

    # ======================================================================
    # PUBLIC: Preview applying template to existing device
    # ======================================================================

    def preview_existing_device(
        self,
        device_id: str,
        template_version_id: str,
        deployment: DeploymentConfigInput | None,
        scope: AccessScope,
    ) -> TemplateInheritancePlanResponse:
        require_template_read(scope)
        device = TenantGuard.device(self.db, device_id, scope)
        version = TenantGuard.device_template_version(self.db, template_version_id, scope)
        template = self.template_repo.get_by_id(version.template_id)
        assert template is not None
        gateway = self.db.get(Gateway, device.gateway_id)
        assert gateway is not None

        tpl_sensors = self.sensor_repo.list_by_version(version.id)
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
        active = self.assignment_repo.get_active_for_device(device.id)

        return self._build_plan(
            mode="EXISTING_DEVICE",
            gateway=gateway,
            template=template,
            version=version,
            tpl_sensors=tpl_sensors,
            device=device,
            device_code=device.code,
            device_name=device.name,
            deployment=deployment or DeploymentConfigInput(),
            existing_sensors=existing_sensors,
            existing_protocol_cfg=existing_pc,
            existing_capabilities=existing_caps,
            active_assignment=active,
        )

    # ======================================================================
    # INTERNAL: Execute inheritance plan atomically (caller commits)
    # ======================================================================

    def _apply_plan_in_tx(
        self,
        *,
        device: Device,
        template: DeviceTemplate,
        version: DeviceTemplateVersion,
        plan: TemplateInheritancePlanResponse,
        assignment_source: str,
        idempotency_key: str | None,
        actor_id: str | None,
        actor_name: str | None,
        ip_address: str | None,
        is_new_device: bool,
    ) -> tuple[DeviceTemplateAssignment, TemplateApplySummary]:
        now = utcnow()
        ver_proto = (version.connectivity_protocol or "").upper()
        comm_mode = "POLLING" if ver_proto in _INDUSTRIAL_PROTOCOLS else "PUSH"

        # 1. Instantiate missing template sensors with independent UUIDs & provenance.
        sensors_created = 0
        for sp in plan.sensors_to_create:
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
                    template_version_id=version.id,
                    template_sensor_id=sp.template_sensor_id,
                    is_active=True,
                )
            )
            sensors_created += 1

        # 2. Merge protocol defaults WITHOUT overwriting existing deployment values.
        existing_pc = self.db.scalar(
            _apply_for_update(
                select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == device.id),
                self.db,
                True,
            )
        )
        protocol_updated = False
        if existing_pc is None:
            merged_cfg = sanitize_protocol_config_dict(dict(plan.protocol_defaults))
            self.db.add(
                DeviceProtocolConfig(
                    device_id=device.id,
                    protocol=ver_proto,
                    communication_mode=comm_mode,
                    credential_ref=None,
                    config_json=json.dumps(merged_cfg),
                    last_validated_at=now,
                    last_validation_status="TEMPLATE_INHERITED",
                    last_validation_message="Inherited defaults from published template (not runtime-synchronized).",
                    is_active=True,
                )
            )
            protocol_updated = True
        else:
            existing_cfg = sanitize_protocol_config_dict(_parse_json_dict(existing_pc.config_json))
            changed = False
            for k, v in plan.protocol_defaults.items():
                if k not in existing_cfg or existing_cfg[k] is None:
                    existing_cfg[k] = v
                    changed = True
            if changed:
                existing_pc.config_json = json.dumps(existing_cfg)
                existing_pc.last_validated_at = now
                existing_pc.last_validation_status = "TEMPLATE_INHERITED"
                protocol_updated = True

        # Preserve device host/IP only when missing and supplied in deployment defaults.
        if not device.ip_address and plan.protocol_defaults.get("host"):
            device.ip_address = str(plan.protocol_defaults["host"])[:45]
        if not device.gateway_transport_protocol and plan.protocol_defaults.get("uplink_protocol"):
            device.gateway_transport_protocol = str(plan.protocol_defaults["uplink_protocol"])

        # 3. Merge missing capabilities without granting privileged permissions.
        caps_created = 0
        caps_preserved = 0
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
            else:
                caps_preserved += 1

        summary = TemplateApplySummary(
            sensors_created=sensors_created,
            sensors_unchanged=len(plan.sensors_unchanged),
            custom_sensors_preserved=len(plan.existing_custom_sensors),
            capabilities_created=caps_created,
            capabilities_preserved=caps_preserved,
            protocol_config_updated=protocol_updated,
        )

        # 4. Create or promote active DeviceTemplateAssignment to APPLIED.
        active = self.assignment_repo.get_active_for_device(device.id, for_update=True)
        if active is not None and active.template_version_id == version.id:
            assignment = active
            assignment.application_status = APPLICATION_STATUS_APPLIED
            assignment.applied_at = now
            assignment.applied_by = actor_id
            assignment.configuration_fingerprint = plan.configuration_fingerprint
            assignment.applied_summary_json = summary.model_dump_json()
            if idempotency_key and not assignment.idempotency_key:
                assignment.idempotency_key = idempotency_key
        else:
            assignment = DeviceTemplateAssignment(
                device_id=device.id,
                template_version_id=version.id,
                assigned_by=actor_id,
                assigned_at=now,
                assignment_source=assignment_source,
                status=ASSIGNMENT_STATUS_ACTIVE,
                ended_at=None,
                application_status=APPLICATION_STATUS_APPLIED,
                applied_at=now,
                applied_by=actor_id,
                configuration_fingerprint=plan.configuration_fingerprint,
                applied_summary_json=summary.model_dump_json(),
                idempotency_key=idempotency_key,
                is_active=True,
            )
            self.assignment_repo.add(assignment)

        self.db.flush()

        # 5. Transactional audit trail (NO plaintext secrets).
        base_details = {
            "project_id": plan.project_id,
            "gateway_id": device.gateway_id,
            "device_id": device.id,
            "device_code": device.code,
            "template_id": template.id,
            "template_code": template.code,
            "template_version_id": version.id,
            "version_label": version.version_label,
            "configuration_fingerprint": plan.configuration_fingerprint,
            "runtime_synchronized": False,
        }
        if is_new_device:
            record_template_audit(
                self.db,
                action=AUDIT_DEVICE_CREATED_FROM_TEMPLATE,
                resource_type="device",
                resource_id=device.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={**base_details, "summary": summary.model_dump()},
            )
        record_template_audit(
            self.db,
            action=AUDIT_TEMPLATE_CONFIGURATION_APPLIED,
            resource_type="device_template_assignment",
            resource_id=assignment.id,
            user_id=actor_id,
            user_name=actor_name,
            ip_address=ip_address,
            details={**base_details, "summary": summary.model_dump()},
        )
        if sensors_created > 0:
            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_SENSORS_INSTANTIATED,
                resource_type="device",
                resource_id=device.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={
                    **base_details,
                    "sensors_created": sensors_created,
                    "sensor_codes": [s.code for s in plan.sensors_to_create],
                },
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
                details={
                    **base_details,
                    "protocol": ver_proto,
                },
            )
        if caps_created > 0:
            record_template_audit(
                self.db,
                action=AUDIT_TEMPLATE_CAPABILITIES_APPLIED,
                resource_type="device",
                resource_id=device.id,
                user_id=actor_id,
                user_name=actor_name,
                ip_address=ip_address,
                details={
                    **base_details,
                    "capabilities_created": caps_created,
                    "capability_keys": [
                        c.capability_key
                        for c in plan.capabilities_plan
                        if c.classification == CHANGE_CREATE
                    ],
                },
            )

        return assignment, summary

    # ======================================================================
    # PUBLIC: Create new device from published template (atomic, idempotent)
    # ======================================================================

    def create_device_from_template(
        self,
        payload: DeviceFromTemplateCreateRequest,
        scope: AccessScope,
        *,
        idempotency_key: str | None = None,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[TemplateApplyResultResponse, bool]:
        require_template_admin(scope)
        gateway = TenantGuard.gateway(self.db, payload.gateway_id, scope)
        version = TenantGuard.device_template_version(
            self.db,
            payload.template_version_id,
            scope,
        )
        template = self.template_repo.get_by_id(version.template_id, for_update=True)
        assert template is not None

        eff_idem = (idempotency_key or payload.idempotency_key or "").strip() or None
        norm_code = payload.code.strip().upper()

        # Idempotency replay check BEFORE license or duplicate rejection
        if eff_idem:
            prev_assignment = self.db.scalar(
                select(DeviceTemplateAssignment).where(
                    DeviceTemplateAssignment.idempotency_key == eff_idem
                )
            )
            if prev_assignment is not None:
                prev_device = self.db.get(Device, prev_assignment.device_id)
                if prev_device is None or prev_device.gateway_id != gateway.id or prev_device.code != norm_code:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Idempotency-Key was already used for a different device identity.",
                    )
                prev_ver = self.version_repo.get_by_id(prev_assignment.template_version_id)
                assert prev_ver is not None
                prev_tpl = self.template_repo.get_by_id(prev_ver.template_id)
                assert prev_tpl is not None
                saved_summary = TemplateApplySummary.model_validate(prev_assignment.applied_summary or {})
                return (
                    TemplateApplyResultResponse(
                        device_id=prev_device.id,
                        device_code=prev_device.code,
                        device_name=prev_device.name,
                        gateway_id=prev_device.gateway_id,
                        project_id=gateway.project_id,
                        assignment_id=prev_assignment.id,
                        template_id=prev_tpl.id,
                        template_code=prev_tpl.code,
                        template_name=prev_tpl.name,
                        template_version_id=prev_ver.id,
                        version_number=prev_ver.version_number,
                        version_label=prev_ver.version_label,
                        version_status=prev_ver.status,
                        assignment_status=prev_assignment.status,
                        application_status=prev_assignment.application_status,
                        configuration_applied=prev_assignment.application_status == APPLICATION_STATUS_APPLIED,
                        runtime_synchronized=False,
                        credentials_provisioned=self._has_credentials(prev_device.id),
                        device_status=prev_device.status,
                        enrollment_status=prev_device.enrollment_status,
                        idempotent_replay=True,
                        configuration_fingerprint=prev_assignment.configuration_fingerprint or "",
                        applied_at=prev_assignment.applied_at or prev_assignment.assigned_at,
                        applied_by=prev_assignment.applied_by,
                        summary=saved_summary,
                        warnings=["Idempotent replay: returning previously created device without duplication."],
                    ),
                    False,
                )

        # Enforce device license capacity before creating a new device.
        snapshot = license_policy.get_snapshot(self.db)
        current_count = license_usage.count_devices(self.db)
        license_policy.ensure_capacity(
            snapshot,
            LicenseFeature.DEVICES,
            current_count=current_count,
        )

        tpl_sensors = self.sensor_repo.list_by_version(version.id)
        plan = self._build_plan(
            mode="NEW_DEVICE",
            gateway=gateway,
            template=template,
            version=version,
            tpl_sensors=tpl_sensors,
            device=None,
            device_code=norm_code,
            device_name=payload.name,
            deployment=payload.deployment,
            existing_sensors=[],
            existing_protocol_cfg=None,
            existing_capabilities=[],
            active_assignment=None,
        )

        if payload.expected_fingerprint and payload.expected_fingerprint != plan.configuration_fingerprint:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Preview fingerprint is stale; re-run preview before creating the device.",
            )
        if not plan.can_apply:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="; ".join(plan.blocking_issues) or "Template cannot be applied due to blocking conflicts.",
            )

        ver_proto = (version.connectivity_protocol or "").upper()
        comm_mode = "POLLING" if ver_proto in _INDUSTRIAL_PROTOCOLS else "PUSH"

        try:
            # Create device WITHOUT issuing credentials or auto-activating.
            device = Device(
                gateway_id=gateway.id,
                code=norm_code,
                name=payload.name.strip(),
                description=payload.description,
                device_category=template.device_category,
                management_method=version.management_method,
                connectivity_protocol=ver_proto,
                gateway_transport_protocol=plan.protocol_defaults.get("uplink_protocol") or version.gateway_transport_protocol,
                communication_mode=comm_mode,
                manufacturer=template.manufacturer,
                model=template.model,
                serial_number=payload.serial_number,
                firmware_version=payload.firmware_version,
                hardware_version=payload.hardware_version,
                mac_address=payload.mac_address,
                ip_address=(payload.deployment.ip_address or payload.deployment.host or None),
                status="INACTIVE",
                enrollment_status="PENDING",
                is_active=True,
            )
            self.db.add(device)
            self.db.flush()

            assignment, summary = self._apply_plan_in_tx(
                device=device,
                template=template,
                version=version,
                plan=plan,
                assignment_source="MANUAL",
                idempotency_key=eff_idem,
                actor_id=actor_id,
                actor_name=actor_name,
                ip_address=ip_address,
                is_new_device=True,
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Concurrent creation conflict or duplicate device code / idempotency key.",
            ) from exc

        return (
            TemplateApplyResultResponse(
                device_id=device.id,
                device_code=device.code,
                device_name=device.name,
                gateway_id=device.gateway_id,
                project_id=gateway.project_id,
                assignment_id=assignment.id,
                template_id=template.id,
                template_code=template.code,
                template_name=template.name,
                template_version_id=version.id,
                version_number=version.version_number,
                version_label=version.version_label,
                version_status=version.status,
                assignment_status=assignment.status,
                application_status=assignment.application_status,
                configuration_applied=True,
                runtime_synchronized=False,
                credentials_provisioned=False,
                device_status=device.status,
                enrollment_status=device.enrollment_status,
                idempotent_replay=False,
                configuration_fingerprint=plan.configuration_fingerprint,
                applied_at=assignment.applied_at or assignment.assigned_at,
                applied_by=assignment.applied_by,
                summary=summary,
                warnings=plan.warnings,
            ),
            True,
        )

    # ======================================================================
    # PUBLIC: Apply published template to existing device (atomic, idempotent)
    # ======================================================================

    def apply_to_existing_device(
        self,
        device_id: str,
        payload: ExistingDeviceTemplateApplyRequest,
        scope: AccessScope,
        *,
        actor_id: str | None = None,
        actor_name: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[TemplateApplyResultResponse, bool]:
        require_template_admin(scope)
        TenantGuard.device(self.db, device_id, scope)
        TenantGuard.device_template_version(self.db, payload.template_version_id, scope)

        device = self._lock_device(device_id)
        gateway = self.db.get(Gateway, device.gateway_id)
        assert gateway is not None
        version = self.version_repo.get_by_id(payload.template_version_id, for_update=True)
        assert version is not None
        template = self.template_repo.get_by_id(version.template_id, for_update=True)
        assert template is not None

        tpl_sensors = self.sensor_repo.list_by_version(version.id)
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
        active = self.assignment_repo.get_active_for_device(device.id, for_update=True)

        # Idempotent replay if the SAME version is already APPLIED and matches fingerprint
        # or requires zero new sensors/capabilities/protocol updates.
        plan = self._build_plan(
            mode="EXISTING_DEVICE",
            gateway=gateway,
            template=template,
            version=version,
            tpl_sensors=tpl_sensors,
            device=device,
            device_code=device.code,
            device_name=device.name,
            deployment=payload.deployment or DeploymentConfigInput(),
            existing_sensors=existing_sensors,
            existing_protocol_cfg=existing_pc,
            existing_capabilities=existing_caps,
            active_assignment=active,
        )

        already_applied_same = (
            active is not None
            and active.template_version_id == version.id
            and active.application_status == APPLICATION_STATUS_APPLIED
            and len(plan.sensors_to_create) == 0
            and all(c.classification != CHANGE_CREATE for c in plan.capabilities_plan)
            and all(d.classification != CHANGE_CREATE for d in plan.configuration_diffs)
        )
        if already_applied_same:
            assert active is not None
            saved_summary = TemplateApplySummary.model_validate(
                active.applied_summary or {}
            )
            return (
                TemplateApplyResultResponse(
                    device_id=device.id,
                    device_code=device.code,
                    device_name=device.name,
                    gateway_id=device.gateway_id,
                    project_id=gateway.project_id,
                    assignment_id=active.id,
                    template_id=template.id,
                    template_code=template.code,
                    template_name=template.name,
                    template_version_id=version.id,
                    version_number=version.version_number,
                    version_label=version.version_label,
                    version_status=version.status,
                    assignment_status=active.status,
                    application_status=active.application_status,
                    configuration_applied=True,
                    runtime_synchronized=False,
                    credentials_provisioned=self._has_credentials(device.id),
                    device_status=device.status,
                    enrollment_status=device.enrollment_status,
                    idempotent_replay=True,
                    configuration_fingerprint=active.configuration_fingerprint or plan.configuration_fingerprint,
                    applied_at=active.applied_at or active.assigned_at,
                    applied_by=active.applied_by,
                    summary=saved_summary,
                    warnings=["Idempotent replay: configuration for this template version is already applied."],
                ),
                False,
            )

        if payload.expected_fingerprint != plan.configuration_fingerprint:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Preview fingerprint is stale because template or device state changed; re-run preview before applying.",
            )

        if not plan.can_apply:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="; ".join(plan.blocking_issues) or "Template cannot be applied due to blocking conflicts.",
            )

        try:
            assignment, summary = self._apply_plan_in_tx(
                device=device,
                template=template,
                version=version,
                plan=plan,
                assignment_source=payload.assignment_source,
                idempotency_key=None,
                actor_id=actor_id,
                actor_name=actor_name,
                ip_address=ip_address,
                is_new_device=False,
            )
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Concurrent template application conflict; rolled back cleanly.",
            ) from exc

        return (
            TemplateApplyResultResponse(
                device_id=device.id,
                device_code=device.code,
                device_name=device.name,
                gateway_id=device.gateway_id,
                project_id=gateway.project_id,
                assignment_id=assignment.id,
                template_id=template.id,
                template_code=template.code,
                template_name=template.name,
                template_version_id=version.id,
                version_number=version.version_number,
                version_label=version.version_label,
                version_status=version.status,
                assignment_status=assignment.status,
                application_status=assignment.application_status,
                configuration_applied=True,
                runtime_synchronized=False,
                credentials_provisioned=self._has_credentials(device.id),
                device_status=device.status,
                enrollment_status=device.enrollment_status,
                idempotent_replay=False,
                configuration_fingerprint=plan.configuration_fingerprint,
                applied_at=assignment.applied_at or assignment.assigned_at,
                applied_by=assignment.applied_by,
                summary=summary,
                warnings=plan.warnings,
            ),
            True,
        )

    # ======================================================================
    # PUBLIC: Inspect device template configuration & sensor provenance
    # ======================================================================

    def get_device_template_configuration(
        self,
        device_id: str,
        scope: AccessScope,
    ) -> DeviceTemplateConfigurationResponse:
        require_template_read(scope)
        device = TenantGuard.device(self.db, device_id, scope)
        active = self.assignment_repo.get_active_for_device(device.id)
        sensors = list(
            self.db.scalars(
                select(Sensor)
                .where(Sensor.device_id == device.id)
                .order_by(Sensor.code.asc())
            ).all()
        )
        inherited_sensors = [
            _sensor_orm_to_plan_entry(s, classification=CHANGE_UNCHANGED)
            for s in sensors
            if bool(s.is_active) and (s.source or "MANUAL") == SENSOR_SOURCE_TEMPLATE
        ]
        custom_sensors = [
            _sensor_orm_to_plan_entry(s, classification=CHANGE_PRESERVE)
            for s in sensors
            if bool(s.is_active) and (s.source or "MANUAL") != SENSOR_SOURCE_TEMPLATE
        ]
        inactive_sensors = [
            _sensor_orm_to_plan_entry(s, classification=CHANGE_PRESERVE)
            for s in sensors
            if not bool(s.is_active)
        ]
        pc = self.db.scalar(
            select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == device.id)
        )
        caps = list(
            self.db.scalars(
                select(DeviceCapability)
                .where(DeviceCapability.device_id == device.id)
                .order_by(DeviceCapability.capability_key.asc())
            ).all()
        )
        app_status = active.application_status if active else None
        is_applied = app_status == APPLICATION_STATUS_APPLIED

        return DeviceTemplateConfigurationResponse(
            device_id=device.id,
            device_code=device.code,
            device_name=device.name,
            device_status=device.status,
            enrollment_status=device.enrollment_status,
            has_assignment=active is not None,
            configuration_applied=is_applied,
            runtime_synchronized=False,
            credentials_provisioned=self._has_credentials(device.id),
            assignment=assignment_to_response(active) if active is not None else None,
            application_status=app_status,
            applied_at=active.applied_at if active else None,
            applied_by=active.applied_by if active else None,
            configuration_fingerprint=active.configuration_fingerprint if active else None,
            applied_summary=active.applied_summary if active else None,
            inherited_sensors=inherited_sensors,
            custom_sensors=custom_sensors,
            inactive_sensors=inactive_sensors,
            protocol_config=(
                {
                    "protocol": pc.protocol,
                    "communication_mode": pc.communication_mode,
                    "config": sanitize_protocol_config_dict(_parse_json_dict(pc.config_json)),
                    "last_validation_status": pc.last_validation_status,
                    "last_validation_message": pc.last_validation_message,
                }
                if pc is not None
                else None
            ),
            capabilities=[
                {
                    "capability_key": c.capability_key,
                    "display_name": c.display_name,
                    "category": c.category,
                    "supported": bool(c.supported),
                    "source": c.source,
                }
                for c in caps
            ],
        )
