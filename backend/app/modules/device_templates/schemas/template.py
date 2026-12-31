"""
app/modules/device_templates/schemas/template.py

Pydantic v2 schemas for reusable device templates, versions, sensors,
comparison, configuration preview, and device template assignments.
"""

from __future__ import annotations

import math
import re
from typing import Any, Literal, Optional

from pydantic import Field, field_validator, model_validator

from app.modules.device_templates.constants import (
    ASSIGNMENT_SOURCE_MANUAL,
    VALID_ASSIGNMENT_SOURCES,
    VALID_CONNECTIVITY_PROTOCOLS,
    VALID_DEVICE_CATEGORIES,
    VALID_GATEWAY_TRANSPORTS,
    VALID_MANAGEMENT_METHODS,
    VALID_SENSOR_DATA_TYPES,
    VALID_TEMPLATE_STATUSES,
    VALID_TEMPLATE_VERSION_STATUSES,
)
from app.modules.device_templates.schemas.common import (
    StrictRequestSchema,
    TemplateResponseSchema,
    UTCDateTime,
)
from app.modules.device_templates.validators.protocol import (
    validate_capabilities,
    validate_template_protocol_config,
)
from app.modules.device_templates.validators.security import (
    assert_safe_string_value,
    validate_metadata_schema,
)
from app.modules.sensors.schemas.sensor import ModbusRegisterMapping

_TEMPLATE_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
_VERSION_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,49}$")
_SENSOR_CODE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,19}$")

TemplateCategoryLiteral = Literal["VIRTUAL", "EMBEDDED", "LINUX", "INDUSTRIAL", "UNCLASSIFIED"]
TemplateStatusLiteral = Literal["ACTIVE", "INACTIVE", "DEPRECATED", "ARCHIVED"]
TemplateMutableStatusLiteral = Literal["ACTIVE", "INACTIVE", "DEPRECATED"]
TemplateVersionStatusLiteral = Literal["DRAFT", "PUBLISHED", "DEPRECATED"]
ConnectivityProtocolLiteral = Literal[
    "MQTT",
    "HTTP",
    "COAP",
    "WEBSOCKET",
    "MODBUS_TCP",
    "MODBUS_RTU",
    "OPC_UA",
]
GatewayTransportLiteral = Literal["MQTT", "HTTP", "COAP", "WEBSOCKET"]
ManagementMethodLiteral = Literal[
    "VES_MANAGED",
    "SSH_MANAGED",
    "GATEWAY_MANAGED",
    "EXTERNALLY_MANAGED",
    "MANUAL",
]
SensorDataTypeLiteral = Literal["number", "boolean", "string", "json", "geo"]
AssignmentSourceLiteral = Literal["MANUAL", "ENROLLMENT", "UPGRADE", "ROLLBACK"]


def _validate_template_code(value: str) -> str:
    cleaned = value.strip().upper()
    if not _TEMPLATE_CODE_RE.match(cleaned):
        raise ValueError(
            "code must be 2-64 characters using letters, digits, '.', '_', or '-'."
        )
    return cleaned


def _validate_version_label(value: str) -> str:
    cleaned = value.strip()
    if not _VERSION_LABEL_RE.match(cleaned):
        raise ValueError(
            "version_label must be 1-50 characters using letters, digits, '.', '_', '+', or '-'."
        )
    return cleaned


def _validate_sensor_code(value: str) -> str:
    cleaned = value.strip().upper()
    if not _SENSOR_CODE_RE.match(cleaned):
        raise ValueError(
            "sensor code must be 2-20 characters using letters, digits, '.', '_', or '-'."
        )
    return cleaned


def _validate_optional_safe_text(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    assert_safe_string_value(cleaned, field_path=field_name)
    return cleaned


# ===========================================================================
# SENSOR SCHEMAS
# ===========================================================================

class TemplateSensorCreate(StrictRequestSchema):
    code: str = Field(..., min_length=2, max_length=20)
    name: str = Field(..., min_length=2, max_length=150)
    sensor_type: str = Field("CUSTOM", min_length=1, max_length=50)
    unit: Optional[str] = Field(None, max_length=20)
    data_type: SensorDataTypeLiteral = "number"
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    default_value: Optional[str] = Field(None, max_length=255)
    sampling_interval: Optional[int] = Field(5, ge=1, le=86400)
    calibration_scale: float = Field(1.0)
    calibration_offset: float = Field(0.0)
    register_mapping: Optional[dict[str, Any]] = None
    is_required: bool = True
    display_order: int = Field(0, ge=0, le=100000)

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str) -> str:
        return _validate_sensor_code(value)

    @field_validator("unit", mode="before")
    @classmethod
    def sanitize_unit(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("sensor_type")
    @classmethod
    def normalize_sensor_type(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("calibration_scale")
    @classmethod
    def check_scale(cls, value: float) -> float:
        if not math.isfinite(value) or value == 0.0:
            raise ValueError("calibration_scale must be a finite non-zero number.")
        return value

    @field_validator("calibration_offset")
    @classmethod
    def check_offset(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("calibration_offset must be a finite number.")
        return value

    @field_validator("min_value", "max_value")
    @classmethod
    def check_finite_bound(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("Bound value must be a finite number.")
        return value

    @model_validator(mode="after")
    def check_bounds(self) -> "TemplateSensorCreate":
        if (
            self.min_value is not None
            and self.max_value is not None
            and self.min_value > self.max_value
        ):
            raise ValueError("min_value must be less than or equal to max_value.")
        return self


class TemplateSensorUpdate(StrictRequestSchema):
    code: Optional[str] = Field(None, min_length=2, max_length=20)
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    sensor_type: Optional[str] = Field(None, min_length=1, max_length=50)
    unit: Optional[str] = Field(None, max_length=20)
    data_type: Optional[SensorDataTypeLiteral] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    default_value: Optional[str] = Field(None, max_length=255)
    sampling_interval: Optional[int] = Field(None, ge=1, le=86400)
    calibration_scale: Optional[float] = None
    calibration_offset: Optional[float] = None
    register_mapping: Optional[dict[str, Any]] = None
    is_required: Optional[bool] = None
    display_order: Optional[int] = Field(None, ge=0, le=100000)

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str | None) -> str | None:
        return _validate_sensor_code(value) if value is not None else None

    @field_validator("unit", mode="before")
    @classmethod
    def sanitize_unit(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("sensor_type")
    @classmethod
    def normalize_sensor_type(cls, value: str | None) -> str | None:
        return value.strip().upper() if value is not None else None

    @field_validator("calibration_scale")
    @classmethod
    def check_scale(cls, value: float | None) -> float | None:
        if value is not None and (not math.isfinite(value) or value == 0.0):
            raise ValueError("calibration_scale must be a finite non-zero number.")
        return value

    @field_validator("calibration_offset")
    @classmethod
    def check_offset(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("calibration_offset must be a finite number.")
        return value

    @field_validator("min_value", "max_value")
    @classmethod
    def check_finite_bound(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("Bound value must be a finite number.")
        return value


class TemplateSensorResponse(TemplateResponseSchema):
    id: str
    template_version_id: str
    code: str
    name: str
    sensor_type: str
    unit: Optional[str] = None
    data_type: str
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    default_value: Optional[str] = None
    sampling_interval: Optional[int] = None
    calibration_scale: float
    calibration_offset: float
    register_mapping: Optional[dict[str, Any]] = None
    is_required: bool
    display_order: int
    is_active: bool
    created_at: UTCDateTime
    updated_at: UTCDateTime


# ===========================================================================
# VERSION SCHEMAS
# ===========================================================================

class InitialTemplateVersionCreate(StrictRequestSchema):
    version_label: str = Field("1.0.0", min_length=1, max_length=50)
    connectivity_protocol: ConnectivityProtocolLiteral = "MODBUS_TCP"
    gateway_transport_protocol: Optional[GatewayTransportLiteral] = None
    management_method: ManagementMethodLiteral = "MANUAL"
    protocol_config: Optional[dict[str, Any]] = None
    capabilities: list[Any] = Field(default_factory=list, max_length=50)
    metadata_schema: Optional[dict[str, Any]] = None
    change_notes: Optional[str] = Field(None, max_length=2000)

    @field_validator("version_label")
    @classmethod
    def check_label(cls, value: str) -> str:
        return _validate_version_label(value)

    @field_validator("change_notes")
    @classmethod
    def check_notes(cls, value: str | None) -> str | None:
        return _validate_optional_safe_text(value, "initial_version.change_notes")

    @model_validator(mode="after")
    def validate_configs(self) -> "InitialTemplateVersionCreate":
        self.protocol_config = validate_template_protocol_config(
            self.connectivity_protocol,
            self.gateway_transport_protocol,
            self.protocol_config,
        )
        self.capabilities = validate_capabilities(self.capabilities)
        self.metadata_schema = validate_metadata_schema(self.metadata_schema)
        return self


class TemplateVersionCreate(StrictRequestSchema):
    version_label: str = Field(..., min_length=1, max_length=50)
    clone_from_version_id: Optional[str] = Field(None, min_length=1, max_length=36)
    clone_sensors: bool = True
    connectivity_protocol: Optional[ConnectivityProtocolLiteral] = None
    gateway_transport_protocol: Optional[GatewayTransportLiteral] = None
    management_method: Optional[ManagementMethodLiteral] = None
    protocol_config: Optional[dict[str, Any]] = None
    capabilities: Optional[list[Any]] = Field(None, max_length=50)
    metadata_schema: Optional[dict[str, Any]] = None
    change_notes: Optional[str] = Field(None, max_length=2000)

    @field_validator("version_label")
    @classmethod
    def check_label(cls, value: str) -> str:
        return _validate_version_label(value)

    @field_validator("change_notes")
    @classmethod
    def check_notes(cls, value: str | None) -> str | None:
        return _validate_optional_safe_text(value, "change_notes")


class TemplateVersionUpdate(StrictRequestSchema):
    version_label: Optional[str] = Field(None, min_length=1, max_length=50)
    connectivity_protocol: Optional[ConnectivityProtocolLiteral] = None
    gateway_transport_protocol: Optional[GatewayTransportLiteral] = None
    management_method: Optional[ManagementMethodLiteral] = None
    protocol_config: Optional[dict[str, Any]] = None
    capabilities: Optional[list[Any]] = Field(None, max_length=50)
    metadata_schema: Optional[dict[str, Any]] = None
    change_notes: Optional[str] = Field(None, max_length=2000)

    @field_validator("version_label")
    @classmethod
    def check_label(cls, value: str | None) -> str | None:
        return _validate_version_label(value) if value is not None else None

    @field_validator("change_notes")
    @classmethod
    def check_notes(cls, value: str | None) -> str | None:
        return _validate_optional_safe_text(value, "change_notes")


class TemplateVersionPublishRequest(StrictRequestSchema):
    change_notes: Optional[str] = Field(None, max_length=2000)

    @field_validator("change_notes")
    @classmethod
    def check_notes(cls, value: str | None) -> str | None:
        return _validate_optional_safe_text(value, "change_notes")


class TemplateVersionDeprecateRequest(StrictRequestSchema):
    reason: Optional[str] = Field(None, max_length=500)

    @field_validator("reason")
    @classmethod
    def check_reason(cls, value: str | None) -> str | None:
        return _validate_optional_safe_text(value, "reason")


class TemplateVersionSummary(TemplateResponseSchema):
    id: str
    template_id: str
    version_number: int
    version_label: str
    connectivity_protocol: str
    gateway_transport_protocol: Optional[str] = None
    management_method: str
    status: str
    sensor_count: int = 0
    published_at: Optional[UTCDateTime] = None
    published_by: Optional[str] = None
    change_notes: Optional[str] = None
    is_active: bool
    created_at: UTCDateTime
    updated_at: UTCDateTime


class TemplateVersionResponse(TemplateVersionSummary):
    protocol_config: Optional[dict[str, Any]] = None
    capabilities: list[Any] = Field(default_factory=list)
    metadata_schema: Optional[dict[str, Any]] = None
    sensors: list[TemplateSensorResponse] = Field(default_factory=list)


class FieldDiff(TemplateResponseSchema):
    field: str
    from_value: Any
    to_value: Any


class SensorDiffEntry(TemplateResponseSchema):
    code: str
    change_type: Literal["ADDED", "REMOVED", "MODIFIED", "UNCHANGED"]
    from_sensor: Optional[dict[str, Any]] = None
    to_sensor: Optional[dict[str, Any]] = None
    changed_fields: list[FieldDiff] = Field(default_factory=list)


class TemplateVersionCompareResponse(TemplateResponseSchema):
    template_id: str
    source_version: TemplateVersionSummary
    target_version: TemplateVersionSummary
    configuration_diffs: list[FieldDiff] = Field(default_factory=list)
    sensors_added: list[SensorDiffEntry] = Field(default_factory=list)
    sensors_removed: list[SensorDiffEntry] = Field(default_factory=list)
    sensors_modified: list[SensorDiffEntry] = Field(default_factory=list)
    sensors_unchanged_count: int = 0


# ===========================================================================
# TEMPLATE SCHEMAS
# ===========================================================================

class DeviceTemplateCreate(StrictRequestSchema):
    project_id: str = Field(..., min_length=1, max_length=36)
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=150)
    description: Optional[str] = Field(None, max_length=2000)
    device_category: TemplateCategoryLiteral = "UNCLASSIFIED"
    manufacturer: Optional[str] = Field(None, max_length=100)
    model: Optional[str] = Field(None, max_length=100)
    initial_version: Optional[InitialTemplateVersionCreate] = None

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str) -> str:
        return _validate_template_code(value)

    @field_validator("description", "manufacturer", "model")
    @classmethod
    def check_safe_optional_text(cls, value: str | None) -> str | None:
        return _validate_optional_safe_text(value, "template metadata")


class DeviceTemplateUpdate(StrictRequestSchema):
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    description: Optional[str] = Field(None, max_length=2000)
    device_category: Optional[TemplateCategoryLiteral] = None
    manufacturer: Optional[str] = Field(None, max_length=100)
    model: Optional[str] = Field(None, max_length=100)
    status: Optional[TemplateMutableStatusLiteral] = None

    @field_validator("description", "manufacturer", "model")
    @classmethod
    def check_safe_optional_text(cls, value: str | None) -> str | None:
        return _validate_optional_safe_text(value, "template metadata")


class DeviceTemplateDuplicateRequest(StrictRequestSchema):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=150)
    description: Optional[str] = Field(None, max_length=2000)
    target_project_id: Optional[str] = Field(None, min_length=1, max_length=36)
    source_version_id: Optional[str] = Field(None, min_length=1, max_length=36)
    version_label: str = Field("1.0.0", min_length=1, max_length=50)

    @field_validator("code")
    @classmethod
    def check_code(cls, value: str) -> str:
        return _validate_template_code(value)

    @field_validator("version_label")
    @classmethod
    def check_label(cls, value: str) -> str:
        return _validate_version_label(value)

    @field_validator("description")
    @classmethod
    def check_description(cls, value: str | None) -> str | None:
        return _validate_optional_safe_text(value, "description")


class DeviceTemplateArchiveRequest(StrictRequestSchema):
    reason: Optional[str] = Field(None, max_length=500)

    @field_validator("reason")
    @classmethod
    def check_reason(cls, value: str | None) -> str | None:
        return _validate_optional_safe_text(value, "reason")


class DeviceTemplateSummary(TemplateResponseSchema):
    id: str
    project_id: str
    code: str
    name: str
    description: Optional[str] = None
    device_category: str
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    status: str
    created_by: Optional[str] = None
    version_count: int = 0
    latest_version_id: Optional[str] = None
    latest_version_number: Optional[int] = None
    latest_version_label: Optional[str] = None
    latest_version_status: Optional[str] = None
    latest_connectivity_protocol: Optional[str] = None
    published_version_id: Optional[str] = None
    published_version_label: Optional[str] = None
    is_active: bool
    created_at: UTCDateTime
    updated_at: UTCDateTime


class DeviceTemplateDetail(DeviceTemplateSummary):
    versions: list[TemplateVersionSummary] = Field(default_factory=list)


class DeviceTemplateListResponse(TemplateResponseSchema):
    total: int
    page: int
    page_size: int
    total_pages: int
    items: list[DeviceTemplateSummary]


# ===========================================================================
# ASSIGNMENT & PREVIEW SCHEMAS
# ===========================================================================

class TemplatePreviewRequest(StrictRequestSchema):
    template_version_id: str = Field(..., min_length=1, max_length=36)
    deployment: Optional[dict[str, Any]] = None


class ProposedTemplateConfiguration(TemplateResponseSchema):
    connectivity_protocol: str
    gateway_transport_protocol: Optional[str] = None
    management_method: str
    protocol_config: Optional[dict[str, Any]] = None
    capabilities: list[Any] = Field(default_factory=list)
    metadata_schema: Optional[dict[str, Any]] = None


class TemplatePreviewResponse(TemplateResponseSchema):
    device_id: str
    device_code: str
    device_name: str
    device_protocol: str
    project_id: str
    gateway_id: str
    template_id: str
    template_code: str
    template_name: str
    template_status: str
    template_version_id: str
    version_number: int
    version_label: str
    version_status: str
    compatible: bool
    blocking_issues: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    config_state: str = "PREVIEW_ONLY"
    applied_to_runtime: bool = False
    mutated: bool = False
    current_assignment_version_id: Optional[str] = None
    proposed_configuration: ProposedTemplateConfiguration
    proposed_sensors: list[TemplateSensorResponse] = Field(default_factory=list)
    deployment_separated_fields: list[str] = Field(default_factory=list)
    # Phase 5A.3.2-E additive preview fields (preserve full Phase C compatibility)
    mode: str = "EXISTING_DEVICE"
    configuration_fingerprint: Optional[str] = None
    can_apply: bool = False
    existing_assignment_id: Optional[str] = None
    existing_application_status: Optional[str] = None
    sensors_to_create: list[dict[str, Any]] = Field(default_factory=list)
    sensors_unchanged: list[dict[str, Any]] = Field(default_factory=list)
    existing_custom_sensors: list[dict[str, Any]] = Field(default_factory=list)
    protocol_defaults: dict[str, Any] = Field(default_factory=dict)
    capabilities_plan: list[dict[str, Any]] = Field(default_factory=list)
    configuration_diffs: list[dict[str, Any]] = Field(default_factory=list)
    missing_deployment_fields: list[str] = Field(default_factory=list)
    conflicts: list[dict[str, Any]] = Field(default_factory=list)


class TemplateAssignmentCreate(StrictRequestSchema):
    template_version_id: str = Field(..., min_length=1, max_length=36)
    assignment_source: AssignmentSourceLiteral = ASSIGNMENT_SOURCE_MANUAL


class TemplateAssignmentResponse(TemplateResponseSchema):
    id: str
    device_id: str
    template_version_id: str
    template_id: str
    template_code: str
    template_name: str
    template_status: str
    version_number: int
    version_label: str
    version_status: str
    connectivity_protocol: str
    assigned_by: Optional[str] = None
    assigned_at: UTCDateTime
    assignment_source: str
    status: str
    ended_at: Optional[UTCDateTime] = None
    assignment_mode: str = "METADATA_ONLY"
    applied_to_runtime: bool = False
    application_status: str = "ASSIGNED_ONLY"
    configuration_applied: bool = False
    runtime_synchronized: bool = False
    applied_at: Optional[UTCDateTime] = None
    applied_by: Optional[str] = None
    configuration_fingerprint: Optional[str] = None
    applied_summary: Optional[dict[str, Any]] = None
    runtime_config_note: str = (
        "Phase 5A.3.2-C records template association metadata only. "
        "Device sensors, runtime configuration, credentials, and telemetry are not modified."
    )
    is_active: bool
    created_at: UTCDateTime
    updated_at: UTCDateTime


class TemplateAssignmentHistoryResponse(TemplateResponseSchema):
    device_id: str
    total: int
    page: int
    page_size: int
    total_pages: int
    active_assignment: Optional[TemplateAssignmentResponse] = None
    items: list[TemplateAssignmentResponse] = Field(default_factory=list)
