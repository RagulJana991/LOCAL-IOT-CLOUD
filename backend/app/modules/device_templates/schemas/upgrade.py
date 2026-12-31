"""
app/modules/device_templates/schemas/upgrade.py

Pydantic v2 schemas for Phase 5A.3.2-F template version upgrades,
configuration snapshots, and controlled rollback.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import Field

from app.modules.device_templates.schemas.common import (
    StrictRequestSchema,
    TemplateResponseSchema,
    UTCDateTime,
)
from app.modules.device_templates.schemas.inheritance import (
    CapabilityPlanEntry,
    ConfigurationDiffEntry,
    DeploymentConfigInput,
    InheritanceConflict,
)

UpgradeSensorClassification = Literal[
    "ADDED",
    "UNCHANGED",
    "MODIFIED",
    "REMOVED",
    "CONFLICT",
    "CUSTOM",
]

SnapshotTypeLiteral = Literal["PRE_UPGRADE", "PRE_ROLLBACK", "MANUAL"]


class SensorFieldChange(TemplateResponseSchema):
    field: str
    old_value: Any = None
    new_value: Any = None


class UpgradeSensorPlanEntry(TemplateResponseSchema):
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
    classification: UpgradeSensorClassification
    action: Literal["CREATE", "REACTIVATE", "UPDATE", "KEEP", "DEACTIVATE", "PRESERVE", "BLOCK"]
    existing_sensor_id: Optional[str] = None
    existing_sensor_status: Optional[str] = None
    existing_is_active: Optional[bool] = None
    template_sensor_id: Optional[str] = None
    source: str = "TEMPLATE"
    has_historical_readings: bool = False
    changed_fields: list[SensorFieldChange] = Field(default_factory=list)
    note: Optional[str] = None


class AvailableTemplateVersion(TemplateResponseSchema):
    template_version_id: str
    version_number: int
    version_label: str
    status: str
    connectivity_protocol: str
    sensor_count: int
    published_at: Optional[UTCDateTime] = None
    change_notes: Optional[str] = None
    sensors_added_count: int = 0
    sensors_modified_count: int = 0
    sensors_removed_count: int = 0
    sensors_unchanged_count: int = 0
    is_newer: bool = False
    is_current: bool = False


class DeviceTemplateUpdatesResponse(TemplateResponseSchema):
    device_id: str
    device_code: str
    device_name: str
    has_applied_template: bool
    update_available: bool
    template_id: Optional[str] = None
    template_code: Optional[str] = None
    template_name: Optional[str] = None
    current_assignment_id: Optional[str] = None
    current_version_id: Optional[str] = None
    current_version_number: Optional[int] = None
    current_version_label: Optional[str] = None
    current_sensor_count: int = 0
    latest_version_id: Optional[str] = None
    latest_version_number: Optional[int] = None
    latest_version_label: Optional[str] = None
    available_versions: list[AvailableTemplateVersion] = Field(default_factory=list)
    rollback_available: bool = False
    latest_snapshot_id: Optional[str] = None
    snapshot_count: int = 0
    runtime_synchronized: bool = False
    credentials_provisioned: bool = False


class TemplateUpgradePreviewRequest(StrictRequestSchema):
    target_version_id: str = Field(..., min_length=1, max_length=36)
    deactivate_removed_sensors: bool = True
    update_modified_sensors: bool = True
    deployment: Optional[DeploymentConfigInput] = None


class TemplateUpgradeApplyRequest(TemplateUpgradePreviewRequest):
    expected_fingerprint: str = Field(..., min_length=16, max_length=64)
    reason: Optional[str] = Field(None, max_length=255)


class UpgradeOverviewMetrics(TemplateResponseSchema):
    current_active_sensors: int = 0
    proposed_active_sensors: int = 0
    sensors_added: int = 0
    sensors_reactivated: int = 0
    sensors_modified: int = 0
    sensors_removed: int = 0
    sensors_unchanged: int = 0
    custom_sensors_preserved: int = 0
    conflicts_count: int = 0


class TemplateUpgradePreviewResponse(TemplateResponseSchema):
    configuration_fingerprint: str
    can_apply: bool
    mutated: bool = False
    applied_to_runtime: bool = False
    already_at_target: bool = False
    device_id: str
    device_code: str
    device_name: str
    device_protocol: str
    template_id: str
    template_code: str
    template_name: str
    current_assignment_id: str
    source_version_id: str
    source_version_number: int
    source_version_label: str
    target_version_id: str
    target_version_number: int
    target_version_label: str
    target_version_status: str
    metrics: UpgradeOverviewMetrics
    sensors_plan: list[UpgradeSensorPlanEntry] = Field(default_factory=list)
    sensors_added: list[UpgradeSensorPlanEntry] = Field(default_factory=list)
    sensors_modified: list[UpgradeSensorPlanEntry] = Field(default_factory=list)
    sensors_removed: list[UpgradeSensorPlanEntry] = Field(default_factory=list)
    sensors_unchanged: list[UpgradeSensorPlanEntry] = Field(default_factory=list)
    sensors_custom: list[UpgradeSensorPlanEntry] = Field(default_factory=list)
    sensors_conflict: list[UpgradeSensorPlanEntry] = Field(default_factory=list)
    protocol_diffs: list[ConfigurationDiffEntry] = Field(default_factory=list)
    capabilities_plan: list[CapabilityPlanEntry] = Field(default_factory=list)
    preserved_properties: list[ConfigurationDiffEntry] = Field(default_factory=list)
    conflicts: list[InheritanceConflict] = Field(default_factory=list)
    blocking_issues: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    credentials_preserved: bool = True
    historical_telemetry_preserved: bool = True
    deactivate_removed_sensors: bool = True
    update_modified_sensors: bool = True


class TemplateUpgradeSummary(TemplateResponseSchema):
    sensors_created: int = 0
    sensors_reactivated: int = 0
    sensors_updated: int = 0
    sensors_deactivated: int = 0
    sensors_unchanged: int = 0
    custom_sensors_preserved: int = 0
    capabilities_created: int = 0
    capabilities_preserved: int = 0
    protocol_config_updated: bool = False


class TemplateUpgradeResultResponse(TemplateResponseSchema):
    device_id: str
    device_code: str
    device_name: str
    gateway_id: str
    project_id: str
    previous_assignment_id: Optional[str] = None
    assignment_id: str
    snapshot_id: Optional[str] = None
    snapshot_hash: Optional[str] = None
    template_id: str
    template_code: str
    template_name: str
    source_version_id: Optional[str] = None
    source_version_label: Optional[str] = None
    target_version_id: str
    target_version_number: int
    target_version_label: str
    assignment_status: str
    application_status: str
    assignment_source: str
    configuration_applied: bool = True
    runtime_synchronized: bool = False
    credentials_provisioned: bool = False
    idempotent_replay: bool = False
    configuration_fingerprint: str
    applied_at: UTCDateTime
    applied_by: Optional[str] = None
    summary: TemplateUpgradeSummary
    warnings: list[str] = Field(default_factory=list)


class TemplateRollbackPreviewRequest(StrictRequestSchema):
    snapshot_id: Optional[str] = Field(None, min_length=1, max_length=36)


class TemplateRollbackApplyRequest(StrictRequestSchema):
    snapshot_id: Optional[str] = Field(None, min_length=1, max_length=36)
    expected_fingerprint: str = Field(..., min_length=16, max_length=64)
    reason: Optional[str] = Field(None, max_length=255)


class RollbackSensorPlanEntry(TemplateResponseSchema):
    code: str
    name: str
    sensor_id: Optional[str] = None
    source: str
    action: Literal["DEACTIVATE", "REACTIVATE", "RESTORE", "KEEP", "PRESERVE"]
    current_is_active: Optional[bool] = None
    target_is_active: Optional[bool] = None
    has_historical_readings: bool = False
    changed_fields: list[SensorFieldChange] = Field(default_factory=list)
    note: Optional[str] = None


class TemplateRollbackPreviewResponse(TemplateResponseSchema):
    configuration_fingerprint: str
    can_rollback: bool
    mutated: bool = False
    applied_to_runtime: bool = False
    already_at_snapshot: bool = False
    device_id: str
    device_code: str
    device_name: str
    snapshot_id: str
    snapshot_type: SnapshotTypeLiteral
    snapshot_hash: str
    snapshot_created_at: UTCDateTime
    current_assignment_id: Optional[str] = None
    current_version_id: Optional[str] = None
    current_version_label: Optional[str] = None
    restore_version_id: str
    restore_version_number: int
    restore_version_label: str
    current_active_sensors: int = 0
    restored_active_sensors: int = 0
    sensors_to_deactivate: list[RollbackSensorPlanEntry] = Field(default_factory=list)
    sensors_to_reactivate: list[RollbackSensorPlanEntry] = Field(default_factory=list)
    sensors_to_restore: list[RollbackSensorPlanEntry] = Field(default_factory=list)
    sensors_preserved_manual: list[RollbackSensorPlanEntry] = Field(default_factory=list)
    sensors_unchanged: list[RollbackSensorPlanEntry] = Field(default_factory=list)
    preserved_properties: list[ConfigurationDiffEntry] = Field(default_factory=list)
    capabilities_to_deactivate: list[str] = Field(default_factory=list)
    capabilities_to_restore: list[str] = Field(default_factory=list)
    credentials_preserved: bool = True
    historical_telemetry_preserved: bool = True
    warnings: list[str] = Field(default_factory=list)
    blocking_issues: list[str] = Field(default_factory=list)


class TemplateRollbackSummary(TemplateResponseSchema):
    sensors_deactivated: int = 0
    sensors_reactivated: int = 0
    sensors_restored: int = 0
    manual_sensors_preserved: int = 0
    capabilities_deactivated: int = 0
    capabilities_restored: int = 0
    protocol_settings_restored: bool = False


class TemplateRollbackResultResponse(TemplateResponseSchema):
    device_id: str
    device_code: str
    device_name: str
    gateway_id: str
    project_id: str
    restored_snapshot_id: str
    pre_rollback_snapshot_id: Optional[str] = None
    previous_assignment_id: Optional[str] = None
    assignment_id: str
    template_id: str
    template_code: str
    template_name: str
    from_version_id: Optional[str] = None
    from_version_label: Optional[str] = None
    restored_version_id: str
    restored_version_number: int
    restored_version_label: str
    assignment_status: str
    application_status: str
    assignment_source: str
    configuration_applied: bool = True
    runtime_synchronized: bool = False
    credentials_provisioned: bool = False
    idempotent_replay: bool = False
    configuration_fingerprint: str
    restored_at: UTCDateTime
    restored_by: Optional[str] = None
    summary: TemplateRollbackSummary
    warnings: list[str] = Field(default_factory=list)


class TemplateSnapshotSummary(TemplateResponseSchema):
    id: str
    device_id: str
    assignment_id: Optional[str] = None
    snapshot_type: SnapshotTypeLiteral
    snapshot_reason: Optional[str] = None
    snapshot_hash: str
    template_id: str
    template_code: str
    template_name: str
    template_version_id: str
    version_number: int
    version_label: str
    target_template_version_id: Optional[str] = None
    target_version_label: Optional[str] = None
    sensor_count: int = 0
    active_sensor_count: int = 0
    manual_sensor_count: int = 0
    capability_count: int = 0
    active_credential_count: int = 0
    created_by: Optional[str] = None
    created_by_name: Optional[str] = None
    created_at: UTCDateTime
    restored_at: Optional[UTCDateTime] = None
    restored_by: Optional[str] = None
    restored_by_name: Optional[str] = None
    restored_count: int = 0
    can_rollback: bool = True


class TemplateSnapshotListResponse(TemplateResponseSchema):
    device_id: str
    total: int
    page: int
    page_size: int
    total_pages: int
    items: list[TemplateSnapshotSummary] = Field(default_factory=list)
