"""
app/modules/device_templates/schemas/inheritance.py

Pydantic v2 schemas for Phase 5A.3.2-E automatic sensor, capability, and
protocol configuration inheritance.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import Field, field_validator

from app.modules.device_templates.schemas.common import (
    StrictRequestSchema,
    TemplateResponseSchema,
    UTCDateTime,
)
from app.modules.device_templates.schemas.template import (
    AssignmentSourceLiteral,
    GatewayTransportLiteral,
    TemplateAssignmentResponse,
)
from app.modules.device_templates.validators.security import (
    assert_no_forbidden_template_data,
    is_secret_key,
)

ChangeClassification = Literal[
    "CREATE",
    "UNCHANGED",
    "PRESERVE",
    "REVIEW",
    "CONFLICT",
    "BLOCKED",
]

ConflictSeverity = Literal["BLOCKING", "WARNING"]


class DeploymentConfigInput(StrictRequestSchema):
    """
    Device-specific deployment properties supplied during preview/apply/creation.
    Explicitly forbids credentials, passwords, tokens, and private keys.
    """

    host: Optional[str] = Field(None, min_length=1, max_length=255)
    ip_address: Optional[str] = Field(None, min_length=1, max_length=45)
    port: Optional[int] = Field(None, ge=1, le=65535)
    unit_id: Optional[int] = Field(None, ge=1, le=247)
    serial_port: Optional[str] = Field(None, min_length=1, max_length=128)
    endpoint_url: Optional[str] = Field(None, min_length=1, max_length=500)
    gateway_transport_protocol: Optional[GatewayTransportLiteral] = None
    polling_interval_sec: Optional[int] = Field(None, ge=1, le=86400)
    timeout_ms: Optional[int] = Field(None, ge=200, le=60000)
    retries: Optional[int] = Field(None, ge=0, le=10)
    metadata: Optional[dict[str, Any]] = None

    @field_validator("metadata")
    @classmethod
    def check_no_secrets_in_metadata(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        for k in value.keys():
            if is_secret_key(k):
                raise ValueError(
                    f"Secret or credential field '{k}' is not allowed in device metadata."
                )
        # Disallow embedded private key/token material inside metadata values.
        for k, v in value.items():
            if isinstance(v, (dict, list)):
                # Only reject secret keys recursively; concrete serial/location values ARE allowed on devices.
                _assert_no_secret_keys(v, f"metadata.{k}")
        return value


def _assert_no_secret_keys(data: Any, path: str) -> None:
    if isinstance(data, dict):
        for k, v in data.items():
            if is_secret_key(k):
                raise ValueError(
                    f"Secret or credential field '{path}.{k}' is not allowed in device metadata."
                )
            _assert_no_secret_keys(v, f"{path}.{k}")
    elif isinstance(data, list):
        for idx, item in enumerate(data):
            _assert_no_secret_keys(item, f"{path}[{idx}]")


class DeviceFromTemplatePreviewRequest(StrictRequestSchema):
    gateway_id: str = Field(..., min_length=1, max_length=36)
    template_version_id: str = Field(..., min_length=1, max_length=36)
    code: str = Field(..., min_length=2, max_length=20)
    name: str = Field(..., min_length=3, max_length=150)
    description: Optional[str] = Field(None, max_length=2000)
    serial_number: Optional[str] = Field(None, max_length=100)
    firmware_version: Optional[str] = Field(None, max_length=50)
    hardware_version: Optional[str] = Field(None, max_length=50)
    mac_address: Optional[str] = Field(None, max_length=17)
    deployment: DeploymentConfigInput = Field(default_factory=DeploymentConfigInput)


class DeviceFromTemplateCreateRequest(DeviceFromTemplatePreviewRequest):
    expected_fingerprint: Optional[str] = Field(None, min_length=16, max_length=64)
    idempotency_key: Optional[str] = Field(None, min_length=1, max_length=128)


class ExistingDeviceTemplateApplyRequest(StrictRequestSchema):
    template_version_id: str = Field(..., min_length=1, max_length=36)
    deployment: Optional[DeploymentConfigInput] = None
    expected_fingerprint: str = Field(..., min_length=16, max_length=64)
    assignment_source: AssignmentSourceLiteral = "MANUAL"


class InheritanceConflict(TemplateResponseSchema):
    code: str
    severity: ConflictSeverity
    classification: ChangeClassification
    field: str
    existing_value: Any = None
    proposed_value: Any = None
    message: str
    resolution: str


class SensorPlanEntry(TemplateResponseSchema):
    code: str
    name: str
    sensor_type: str
    unit: Optional[str] = None
    data_type: str
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    default_value: Optional[str] = None
    sampling_interval: Optional[int] = None
    calibration_scale: float = 1.0
    calibration_offset: float = 0.0
    register_mapping: Optional[dict[str, Any]] = None
    is_required: bool = True
    display_order: int = 0
    classification: ChangeClassification
    existing_sensor_id: Optional[str] = None
    template_sensor_id: Optional[str] = None
    source: str = "TEMPLATE"
    is_active: bool = True
    status: str = "ACTIVE"
    last_reading_at: Optional[UTCDateTime] = None
    differences: list[str] = Field(default_factory=list)


class CapabilityPlanEntry(TemplateResponseSchema):
    capability_key: str
    display_name: str
    category: str
    supported: bool = True
    classification: ChangeClassification
    note: Optional[str] = None


class ConfigurationDiffEntry(TemplateResponseSchema):
    section: str
    field: str
    existing_value: Any = None
    proposed_value: Any = None
    classification: ChangeClassification
    note: Optional[str] = None


class TemplateInheritancePlanResponse(TemplateResponseSchema):
    mode: Literal["NEW_DEVICE", "EXISTING_DEVICE"]
    configuration_fingerprint: str
    can_apply: bool
    mutated: bool = False
    applied_to_runtime: bool = False
    template_id: str
    template_code: str
    template_name: str
    template_status: str
    template_version_id: str
    version_number: int
    version_label: str
    version_status: str
    project_id: str
    gateway_id: str
    device_id: Optional[str] = None
    device_code: str
    device_name: str
    device_protocol: str
    existing_assignment_id: Optional[str] = None
    existing_assignment_version_id: Optional[str] = None
    existing_application_status: Optional[str] = None
    sensors_to_create: list[SensorPlanEntry] = Field(default_factory=list)
    sensors_unchanged: list[SensorPlanEntry] = Field(default_factory=list)
    existing_custom_sensors: list[SensorPlanEntry] = Field(default_factory=list)
    protocol_defaults: dict[str, Any] = Field(default_factory=dict)
    capabilities_plan: list[CapabilityPlanEntry] = Field(default_factory=list)
    configuration_diffs: list[ConfigurationDiffEntry] = Field(default_factory=list)
    missing_deployment_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    conflicts: list[InheritanceConflict] = Field(default_factory=list)
    blocking_issues: list[str] = Field(default_factory=list)
    deployment_separated_fields: list[str] = Field(default_factory=list)


class TemplateApplySummary(TemplateResponseSchema):
    sensors_created: int = 0
    sensors_unchanged: int = 0
    custom_sensors_preserved: int = 0
    capabilities_created: int = 0
    capabilities_preserved: int = 0
    protocol_config_updated: bool = False


class TemplateApplyResultResponse(TemplateResponseSchema):
    device_id: str
    device_code: str
    device_name: str
    gateway_id: str
    project_id: str
    assignment_id: str
    template_id: str
    template_code: str
    template_name: str
    template_version_id: str
    version_number: int
    version_label: str
    version_status: str
    assignment_status: str
    application_status: str
    configuration_applied: bool = True
    runtime_synchronized: bool = False
    credentials_provisioned: bool = False
    device_status: str
    enrollment_status: Optional[str] = None
    idempotent_replay: bool = False
    configuration_fingerprint: str
    applied_at: UTCDateTime
    applied_by: Optional[str] = None
    summary: TemplateApplySummary
    warnings: list[str] = Field(default_factory=list)


class DeviceTemplateConfigurationResponse(TemplateResponseSchema):
    device_id: str
    device_code: str
    device_name: str
    device_status: str
    enrollment_status: Optional[str] = None
    has_assignment: bool
    configuration_applied: bool
    runtime_synchronized: bool = False
    credentials_provisioned: bool = False
    assignment: Optional[TemplateAssignmentResponse] = None
    application_status: Optional[str] = None
    applied_at: Optional[UTCDateTime] = None
    applied_by: Optional[str] = None
    configuration_fingerprint: Optional[str] = None
    applied_summary: Optional[dict[str, Any]] = None
    inherited_sensors: list[SensorPlanEntry] = Field(default_factory=list)
    custom_sensors: list[SensorPlanEntry] = Field(default_factory=list)
    inactive_sensors: list[SensorPlanEntry] = Field(default_factory=list)
    protocol_config: Optional[dict[str, Any]] = None
    capabilities: list[dict[str, Any]] = Field(default_factory=list)
