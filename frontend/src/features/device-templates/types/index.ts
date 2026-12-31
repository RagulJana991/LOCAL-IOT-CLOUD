export type TemplateCategory =
  | 'VIRTUAL'
  | 'EMBEDDED'
  | 'LINUX'
  | 'INDUSTRIAL'
  | 'UNCLASSIFIED';

export type TemplateStatus = 'ACTIVE' | 'INACTIVE' | 'DEPRECATED' | 'ARCHIVED';
export type TemplateMutableStatus = 'ACTIVE' | 'INACTIVE' | 'DEPRECATED';
export type TemplateVersionStatus = 'DRAFT' | 'PUBLISHED' | 'DEPRECATED';

export type ConnectivityProtocol =
  | 'MQTT'
  | 'HTTP'
  | 'COAP'
  | 'WEBSOCKET'
  | 'MODBUS_TCP'
  | 'MODBUS_RTU'
  | 'OPC_UA';

export type GatewayTransportProtocol = 'MQTT' | 'HTTP' | 'COAP' | 'WEBSOCKET';

export type ManagementMethod =
  | 'VES_MANAGED'
  | 'SSH_MANAGED'
  | 'GATEWAY_MANAGED'
  | 'EXTERNALLY_MANAGED'
  | 'MANUAL';

export type SensorDataType = 'number' | 'boolean' | 'string' | 'json' | 'geo';
export type ModbusDataType = 'uint16' | 'int16' | 'uint32' | 'int32' | 'float32' | 'bool';
export type ModbusOrder = 'big' | 'little';
export type ModbusFunctionCode = 1 | 2 | 3 | 4;
export type AssignmentSource = 'MANUAL' | 'ENROLLMENT' | 'UPGRADE' | 'ROLLBACK';
export type AssignmentStatus = 'ACTIVE' | 'SUPERSEDED' | 'REMOVED';

export interface ModbusRegisterMapping {
  protocol: 'MODBUS_TCP' | 'MODBUS_RTU' | 'OPC_UA';
  unit_id: number;
  function_code: ModbusFunctionCode;
  register_address: number;
  register_offset: number;
  register_count: number;
  data_type: ModbusDataType;
  word_order: ModbusOrder;
  byte_order: ModbusOrder;
  scale: number;
  offset: number;
  polling_interval_sec?: number | null;
}

export interface TemplateCapabilityObject {
  key: string;
  display_name?: string;
  category?: string;
  required?: boolean;
}

export type TemplateCapability = string | TemplateCapabilityObject;

export interface MetadataPropertySchema {
  type?: 'string' | 'number' | 'integer' | 'boolean' | 'array' | 'object';
  title?: string;
  description?: string;
  format?: string;
  pattern?: string;
  minLength?: number;
  maxLength?: number;
  minimum?: number;
  maximum?: number;
  required?: string[];
  additionalProperties?: boolean;
  [key: string]: unknown;
}

export interface TemplateMetadataSchema {
  $schema?: string;
  $id?: string;
  title?: string;
  description?: string;
  type?: 'object';
  properties?: Record<string, MetadataPropertySchema>;
  required?: string[];
  additionalProperties?: boolean;
}

export interface TemplateSensor {
  id: string;
  template_version_id: string;
  code: string;
  name: string;
  sensor_type: string;
  unit: string | null;
  data_type: SensorDataType;
  min_value: number | null;
  max_value: number | null;
  default_value: string | null;
  sampling_interval: number | null;
  calibration_scale: number;
  calibration_offset: number;
  register_mapping: ModbusRegisterMapping | null;
  is_required: boolean;
  display_order: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TemplateSensorCreatePayload {
  code: string;
  name: string;
  sensor_type?: string;
  unit?: string | null;
  data_type?: SensorDataType;
  min_value?: number | null;
  max_value?: number | null;
  default_value?: string | null;
  sampling_interval?: number | null;
  calibration_scale?: number;
  calibration_offset?: number;
  register_mapping?: ModbusRegisterMapping | null;
  is_required?: boolean;
  display_order?: number;
}

export type TemplateSensorUpdatePayload = Partial<TemplateSensorCreatePayload>;

export interface TemplateVersionSummary {
  id: string;
  template_id: string;
  version_number: number;
  version_label: string;
  connectivity_protocol: ConnectivityProtocol;
  gateway_transport_protocol: GatewayTransportProtocol | null;
  management_method: ManagementMethod;
  status: TemplateVersionStatus;
  sensor_count: number;
  published_at: string | null;
  published_by: string | null;
  change_notes: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TemplateVersionDetail extends TemplateVersionSummary {
  protocol_config: Record<string, unknown> | null;
  capabilities: TemplateCapability[];
  metadata_schema: TemplateMetadataSchema | null;
  sensors: TemplateSensor[];
}

export interface InitialTemplateVersionCreatePayload {
  version_label?: string;
  connectivity_protocol?: ConnectivityProtocol;
  gateway_transport_protocol?: GatewayTransportProtocol | null;
  management_method?: ManagementMethod;
  protocol_config?: Record<string, unknown> | null;
  capabilities?: TemplateCapability[];
  metadata_schema?: TemplateMetadataSchema | null;
  change_notes?: string | null;
}

export interface TemplateVersionCreatePayload {
  version_label: string;
  clone_from_version_id?: string | null;
  clone_sensors?: boolean;
  connectivity_protocol?: ConnectivityProtocol;
  gateway_transport_protocol?: GatewayTransportProtocol | null;
  management_method?: ManagementMethod;
  protocol_config?: Record<string, unknown> | null;
  capabilities?: TemplateCapability[];
  metadata_schema?: TemplateMetadataSchema | null;
  change_notes?: string | null;
}

export interface TemplateVersionUpdatePayload {
  version_label?: string;
  connectivity_protocol?: ConnectivityProtocol;
  gateway_transport_protocol?: GatewayTransportProtocol | null;
  management_method?: ManagementMethod;
  protocol_config?: Record<string, unknown> | null;
  capabilities?: TemplateCapability[];
  metadata_schema?: TemplateMetadataSchema | null;
  change_notes?: string | null;
}

export interface TemplateVersionPublishPayload {
  change_notes?: string | null;
}

export interface TemplateVersionDeprecatePayload {
  reason?: string | null;
}

export interface FieldDiff {
  field: string;
  from_value: unknown;
  to_value: unknown;
}

export interface SensorDiffEntry {
  code: string;
  change_type: 'ADDED' | 'REMOVED' | 'MODIFIED' | 'UNCHANGED';
  from_sensor: Record<string, unknown> | null;
  to_sensor: Record<string, unknown> | null;
  changed_fields: FieldDiff[];
}

export interface TemplateVersionCompareResponse {
  template_id: string;
  source_version: TemplateVersionSummary;
  target_version: TemplateVersionSummary;
  configuration_diffs: FieldDiff[];
  sensors_added: SensorDiffEntry[];
  sensors_removed: SensorDiffEntry[];
  sensors_modified: SensorDiffEntry[];
  sensors_unchanged_count: number;
}

export interface DeviceTemplateSummary {
  id: string;
  project_id: string;
  code: string;
  name: string;
  description: string | null;
  device_category: TemplateCategory;
  manufacturer: string | null;
  model: string | null;
  status: TemplateStatus;
  created_by: string | null;
  version_count: number;
  latest_version_id: string | null;
  latest_version_number: number | null;
  latest_version_label: string | null;
  latest_version_status: TemplateVersionStatus | null;
  latest_connectivity_protocol: ConnectivityProtocol | null;
  published_version_id: string | null;
  published_version_label: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface DeviceTemplateDetail extends DeviceTemplateSummary {
  versions: TemplateVersionSummary[];
}

export interface DeviceTemplateListResponse {
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  items: DeviceTemplateSummary[];
}

export interface DeviceTemplateListParams {
  project_id?: string;
  search?: string;
  status?: TemplateStatus | '';
  device_category?: TemplateCategory | '';
  protocol?: ConnectivityProtocol | '';
  page?: number;
  page_size?: number;
}

export interface DeviceTemplateCreatePayload {
  project_id: string;
  code: string;
  name: string;
  description?: string | null;
  device_category?: TemplateCategory;
  manufacturer?: string | null;
  model?: string | null;
  initial_version?: InitialTemplateVersionCreatePayload;
}

export interface DeviceTemplateUpdatePayload {
  name?: string;
  description?: string | null;
  device_category?: TemplateCategory;
  manufacturer?: string | null;
  model?: string | null;
  status?: TemplateMutableStatus;
}

export interface DeviceTemplateDuplicatePayload {
  code: string;
  name: string;
  description?: string | null;
  target_project_id?: string;
  source_version_id?: string;
  version_label?: string;
}

export interface DeviceTemplateArchivePayload {
  reason?: string | null;
}

export interface TemplatePreviewRequestPayload {
  template_version_id: string;
}

export interface ProposedTemplateConfiguration {
  connectivity_protocol: ConnectivityProtocol;
  gateway_transport_protocol: GatewayTransportProtocol | null;
  management_method: ManagementMethod;
  protocol_config: Record<string, unknown> | null;
  capabilities: TemplateCapability[];
  metadata_schema: TemplateMetadataSchema | null;
}

export interface TemplatePreviewResponse {
  device_id: string;
  device_code: string;
  device_name: string;
  device_protocol: string;
  project_id: string;
  gateway_id: string;
  template_id: string;
  template_code: string;
  template_name: string;
  template_status: TemplateStatus;
  template_version_id: string;
  version_number: number;
  version_label: string;
  version_status: TemplateVersionStatus;
  compatible: boolean;
  blocking_issues: string[];
  warnings: string[];
  config_state: string;
  applied_to_runtime: boolean;
  mutated: boolean;
  current_assignment_version_id: string | null;
  proposed_configuration: ProposedTemplateConfiguration;
  proposed_sensors: TemplateSensor[];
  deployment_separated_fields: string[];
}

export interface TemplateAssignmentCreatePayload {
  template_version_id: string;
  assignment_source?: AssignmentSource;
}

export interface TemplateAssignmentResponse {
  id: string;
  device_id: string;
  template_version_id: string;
  template_id: string;
  template_code: string;
  template_name: string;
  template_status: TemplateStatus;
  version_number: number;
  version_label: string;
  version_status: TemplateVersionStatus;
  connectivity_protocol: ConnectivityProtocol;
  assigned_by: string | null;
  assigned_at: string;
  assignment_source: AssignmentSource;
  status: AssignmentStatus;
  ended_at: string | null;
  assignment_mode: string;
  applied_to_runtime: boolean;
  application_status?: ApplicationStatus;
  configuration_applied?: boolean;
  runtime_synchronized?: boolean;
  applied_at?: string | null;
  applied_by?: string | null;
  configuration_fingerprint?: string | null;
  applied_summary?: Record<string, unknown> | null;
  runtime_config_note: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TemplateAssignmentHistoryResponse {
  device_id: string;
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  active_assignment: TemplateAssignmentResponse | null;
  items: TemplateAssignmentResponse[];
}

// ===========================================================================
// Phase 5A.3.2-E — Configuration Inheritance Types
// ===========================================================================

export type ApplicationStatus = 'ASSIGNED_ONLY' | 'APPLIED' | 'PARTIAL' | 'FAILED';

export type ChangeClassification =
  | 'CREATE'
  | 'UNCHANGED'
  | 'PRESERVE'
  | 'REVIEW'
  | 'CONFLICT'
  | 'BLOCKED';

export interface DeploymentConfigInput {
  host?: string;
  ip_address?: string;
  port?: number;
  unit_id?: number;
  serial_port?: string;
  endpoint_url?: string;
  gateway_transport_protocol?: GatewayTransportProtocol;
  polling_interval_sec?: number;
  timeout_ms?: number;
  retries?: number;
  metadata?: Record<string, unknown>;
}

export interface DeviceFromTemplatePreviewPayload {
  gateway_id: string;
  template_version_id: string;
  code: string;
  name: string;
  description?: string | null;
  serial_number?: string | null;
  firmware_version?: string | null;
  hardware_version?: string | null;
  mac_address?: string | null;
  deployment: DeploymentConfigInput;
}

export interface DeviceFromTemplateCreatePayload extends DeviceFromTemplatePreviewPayload {
  expected_fingerprint?: string;
  idempotency_key?: string;
}

export interface ExistingDeviceTemplateApplyPayload {
  template_version_id: string;
  deployment?: DeploymentConfigInput;
  expected_fingerprint: string;
  assignment_source?: AssignmentSource;
}

export interface InheritanceConflict {
  code: string;
  severity: 'BLOCKING' | 'WARNING';
  classification: ChangeClassification;
  field: string;
  existing_value?: unknown;
  proposed_value?: unknown;
  message: string;
  resolution: string;
}

export interface SensorPlanEntry {
  code: string;
  name: string;
  sensor_type: string;
  unit: string | null;
  data_type: string;
  min_value: number | null;
  max_value: number | null;
  default_value: string | null;
  sampling_interval: number | null;
  calibration_scale: number;
  calibration_offset: number;
  register_mapping: ModbusRegisterMapping | null;
  is_required: boolean;
  display_order: number;
  classification: ChangeClassification;
  existing_sensor_id: string | null;
  template_sensor_id: string | null;
  source: string;
  is_active?: boolean;
  status?: string;
  last_reading_at?: string | null;
  differences: string[];
}

export interface CapabilityPlanEntry {
  capability_key: string;
  display_name: string;
  category: string;
  supported: boolean;
  classification: ChangeClassification;
  note?: string | null;
}

export interface ConfigurationDiffEntry {
  section: string;
  field: string;
  existing_value?: unknown;
  proposed_value?: unknown;
  classification: ChangeClassification;
  note?: string | null;
}

export interface TemplateInheritancePlanResponse {
  mode: 'NEW_DEVICE' | 'EXISTING_DEVICE';
  configuration_fingerprint: string;
  can_apply: boolean;
  mutated: boolean;
  applied_to_runtime: boolean;
  template_id: string;
  template_code: string;
  template_name: string;
  template_status: TemplateStatus;
  template_version_id: string;
  version_number: number;
  version_label: string;
  version_status: TemplateVersionStatus;
  project_id: string;
  gateway_id: string;
  device_id: string | null;
  device_code: string;
  device_name: string;
  device_protocol: string;
  existing_assignment_id: string | null;
  existing_assignment_version_id: string | null;
  existing_application_status: ApplicationStatus | null;
  sensors_to_create: SensorPlanEntry[];
  sensors_unchanged: SensorPlanEntry[];
  existing_custom_sensors: SensorPlanEntry[];
  protocol_defaults: Record<string, unknown>;
  capabilities_plan: CapabilityPlanEntry[];
  configuration_diffs: ConfigurationDiffEntry[];
  missing_deployment_fields: string[];
  warnings: string[];
  conflicts: InheritanceConflict[];
  blocking_issues: string[];
  deployment_separated_fields: string[];
}

export interface TemplateApplySummary {
  sensors_created: number;
  sensors_unchanged: number;
  custom_sensors_preserved: number;
  capabilities_created: number;
  capabilities_preserved: number;
  protocol_config_updated: boolean;
}

export interface TemplateApplyResultResponse {
  device_id: string;
  device_code: string;
  device_name: string;
  gateway_id: string;
  project_id: string;
  assignment_id: string;
  template_id: string;
  template_code: string;
  template_name: string;
  template_version_id: string;
  version_number: number;
  version_label: string;
  version_status: TemplateVersionStatus;
  assignment_status: AssignmentStatus;
  application_status: ApplicationStatus;
  configuration_applied: boolean;
  runtime_synchronized: boolean;
  credentials_provisioned: boolean;
  device_status: string;
  enrollment_status: string | null;
  idempotent_replay: boolean;
  configuration_fingerprint: string;
  applied_at: string;
  applied_by: string | null;
  summary: TemplateApplySummary;
  warnings: string[];
}

export interface DeviceTemplateConfigurationResponse {
  device_id: string;
  device_code: string;
  device_name: string;
  device_status: string;
  enrollment_status: string | null;
  has_assignment: boolean;
  configuration_applied: boolean;
  runtime_synchronized: boolean;
  credentials_provisioned: boolean;
  assignment: (TemplateAssignmentResponse & {
    application_status?: ApplicationStatus;
    configuration_applied?: boolean;
    runtime_synchronized?: boolean;
    applied_at?: string | null;
    applied_by?: string | null;
    configuration_fingerprint?: string | null;
    applied_summary?: Record<string, unknown> | null;
  }) | null;
  application_status: ApplicationStatus | null;
  applied_at: string | null;
  applied_by: string | null;
  configuration_fingerprint: string | null;
  applied_summary: Record<string, unknown> | null;
  inherited_sensors: SensorPlanEntry[];
  custom_sensors: SensorPlanEntry[];
  inactive_sensors?: SensorPlanEntry[];
  protocol_config: {
    protocol: string;
    communication_mode: string;
    config: Record<string, unknown>;
    last_validation_status?: string | null;
    last_validation_message?: string | null;
  } | null;
  capabilities: Array<{
    capability_key: string;
    display_name: string;
    category: string;
    supported: boolean;
    source: string;
  }>;
}

// ===========================================================================
// Phase 5A.3.2-F — Template Version Upgrades, Snapshots & Rollback Types
// ===========================================================================

export type UpgradeSensorClassification =
  | 'ADDED'
  | 'UNCHANGED'
  | 'MODIFIED'
  | 'REMOVED'
  | 'CONFLICT'
  | 'CUSTOM';

export type SnapshotType = 'PRE_UPGRADE' | 'PRE_ROLLBACK' | 'MANUAL';

export interface SensorFieldChange {
  field: string;
  old_value: unknown;
  new_value: unknown;
}

export interface UpgradeSensorPlanEntry {
  code: string;
  name: string;
  sensor_type: string;
  unit: string | null;
  data_type: string;
  min_value: number | null;
  max_value: number | null;
  default_value: string | null;
  sampling_interval: number | null;
  calibration_scale: number;
  calibration_offset: number;
  register_mapping: ModbusRegisterMapping | null;
  is_required: boolean;
  display_order: number;
  classification: UpgradeSensorClassification;
  action: 'CREATE' | 'REACTIVATE' | 'UPDATE' | 'KEEP' | 'DEACTIVATE' | 'PRESERVE' | 'BLOCK';
  existing_sensor_id: string | null;
  existing_sensor_status: string | null;
  existing_is_active: boolean | null;
  template_sensor_id: string | null;
  source: string;
  has_historical_readings: boolean;
  changed_fields: SensorFieldChange[];
  note?: string | null;
}

export interface AvailableTemplateVersion {
  template_version_id: string;
  version_number: number;
  version_label: string;
  status: TemplateVersionStatus;
  connectivity_protocol: ConnectivityProtocol;
  sensor_count: number;
  published_at: string | null;
  change_notes: string | null;
  sensors_added_count: number;
  sensors_modified_count: number;
  sensors_removed_count: number;
  sensors_unchanged_count: number;
  is_newer: boolean;
  is_current: boolean;
}

export interface DeviceTemplateUpdatesResponse {
  device_id: string;
  device_code: string;
  device_name: string;
  has_applied_template: boolean;
  update_available: boolean;
  template_id: string | null;
  template_code: string | null;
  template_name: string | null;
  current_assignment_id: string | null;
  current_version_id: string | null;
  current_version_number: number | null;
  current_version_label: string | null;
  current_sensor_count: number;
  latest_version_id: string | null;
  latest_version_number: number | null;
  latest_version_label: string | null;
  available_versions: AvailableTemplateVersion[];
  rollback_available: boolean;
  latest_snapshot_id: string | null;
  snapshot_count: number;
  runtime_synchronized: boolean;
  credentials_provisioned: boolean;
}

export interface TemplateUpgradePreviewPayload {
  target_version_id: string;
  deactivate_removed_sensors?: boolean;
  update_modified_sensors?: boolean;
  deployment?: DeploymentConfigInput;
}

export interface TemplateUpgradeApplyPayload extends TemplateUpgradePreviewPayload {
  expected_fingerprint: string;
  reason?: string;
}

export interface UpgradeOverviewMetrics {
  current_active_sensors: number;
  proposed_active_sensors: number;
  sensors_added: number;
  sensors_reactivated: number;
  sensors_modified: number;
  sensors_removed: number;
  sensors_unchanged: number;
  custom_sensors_preserved: number;
  conflicts_count: number;
}

export interface TemplateUpgradePreviewResponse {
  configuration_fingerprint: string;
  can_apply: boolean;
  mutated: boolean;
  applied_to_runtime: boolean;
  already_at_target: boolean;
  device_id: string;
  device_code: string;
  device_name: string;
  device_protocol: string;
  template_id: string;
  template_code: string;
  template_name: string;
  current_assignment_id: string;
  source_version_id: string;
  source_version_number: number;
  source_version_label: string;
  target_version_id: string;
  target_version_number: number;
  target_version_label: string;
  target_version_status: TemplateVersionStatus;
  metrics: UpgradeOverviewMetrics;
  sensors_plan: UpgradeSensorPlanEntry[];
  sensors_added: UpgradeSensorPlanEntry[];
  sensors_modified: UpgradeSensorPlanEntry[];
  sensors_removed: UpgradeSensorPlanEntry[];
  sensors_unchanged: UpgradeSensorPlanEntry[];
  sensors_custom: UpgradeSensorPlanEntry[];
  sensors_conflict: UpgradeSensorPlanEntry[];
  protocol_diffs: ConfigurationDiffEntry[];
  capabilities_plan: CapabilityPlanEntry[];
  preserved_properties: ConfigurationDiffEntry[];
  conflicts: InheritanceConflict[];
  blocking_issues: string[];
  warnings: string[];
  credentials_preserved: boolean;
  historical_telemetry_preserved: boolean;
  deactivate_removed_sensors: boolean;
  update_modified_sensors: boolean;
}

export interface TemplateUpgradeSummary {
  sensors_created: number;
  sensors_reactivated: number;
  sensors_updated: number;
  sensors_deactivated: number;
  sensors_unchanged: number;
  custom_sensors_preserved: number;
  capabilities_created: number;
  capabilities_preserved: number;
  protocol_config_updated: boolean;
}

export interface TemplateUpgradeResultResponse {
  device_id: string;
  device_code: string;
  device_name: string;
  gateway_id: string;
  project_id: string;
  previous_assignment_id: string | null;
  assignment_id: string;
  snapshot_id: string | null;
  snapshot_hash: string | null;
  template_id: string;
  template_code: string;
  template_name: string;
  source_version_id: string | null;
  source_version_label: string | null;
  target_version_id: string;
  target_version_number: number;
  target_version_label: string;
  assignment_status: AssignmentStatus;
  application_status: ApplicationStatus;
  assignment_source: AssignmentSource;
  configuration_applied: boolean;
  runtime_synchronized: boolean;
  credentials_provisioned: boolean;
  idempotent_replay: boolean;
  configuration_fingerprint: string;
  applied_at: string;
  applied_by: string | null;
  summary: TemplateUpgradeSummary;
  warnings: string[];
}

export interface TemplateRollbackPreviewPayload {
  snapshot_id?: string | null;
}

export interface TemplateRollbackApplyPayload {
  snapshot_id?: string | null;
  expected_fingerprint: string;
  reason?: string;
}

export interface RollbackSensorPlanEntry {
  code: string;
  name: string;
  sensor_id: string | null;
  source: string;
  action: 'DEACTIVATE' | 'REACTIVATE' | 'RESTORE' | 'KEEP' | 'PRESERVE';
  current_is_active: boolean | null;
  target_is_active: boolean | null;
  has_historical_readings: boolean;
  changed_fields: SensorFieldChange[];
  note?: string | null;
}

export interface TemplateRollbackPreviewResponse {
  configuration_fingerprint: string;
  can_rollback: boolean;
  mutated: boolean;
  applied_to_runtime: boolean;
  already_at_snapshot: boolean;
  device_id: string;
  device_code: string;
  device_name: string;
  snapshot_id: string;
  snapshot_type: SnapshotType;
  snapshot_hash: string;
  snapshot_created_at: string;
  current_assignment_id: string | null;
  current_version_id: string | null;
  current_version_label: string | null;
  restore_version_id: string;
  restore_version_number: number;
  restore_version_label: string;
  current_active_sensors: number;
  restored_active_sensors: number;
  sensors_to_deactivate: RollbackSensorPlanEntry[];
  sensors_to_reactivate: RollbackSensorPlanEntry[];
  sensors_to_restore: RollbackSensorPlanEntry[];
  sensors_preserved_manual: RollbackSensorPlanEntry[];
  sensors_unchanged: RollbackSensorPlanEntry[];
  preserved_properties: ConfigurationDiffEntry[];
  capabilities_to_deactivate: string[];
  capabilities_to_restore: string[];
  credentials_preserved: boolean;
  historical_telemetry_preserved: boolean;
  warnings: string[];
  blocking_issues: string[];
}

export interface TemplateRollbackSummary {
  sensors_deactivated: number;
  sensors_reactivated: number;
  sensors_restored: number;
  manual_sensors_preserved: number;
  capabilities_deactivated: number;
  capabilities_restored: number;
  protocol_settings_restored: boolean;
}

export interface TemplateRollbackResultResponse {
  device_id: string;
  device_code: string;
  device_name: string;
  gateway_id: string;
  project_id: string;
  restored_snapshot_id: string;
  pre_rollback_snapshot_id: string | null;
  previous_assignment_id: string | null;
  assignment_id: string;
  template_id: string;
  template_code: string;
  template_name: string;
  from_version_id: string | null;
  from_version_label: string | null;
  restored_version_id: string;
  restored_version_number: number;
  restored_version_label: string;
  assignment_status: AssignmentStatus;
  application_status: ApplicationStatus;
  assignment_source: AssignmentSource;
  configuration_applied: boolean;
  runtime_synchronized: boolean;
  credentials_provisioned: boolean;
  idempotent_replay: boolean;
  configuration_fingerprint: string;
  restored_at: string;
  restored_by: string | null;
  summary: TemplateRollbackSummary;
  warnings: string[];
}

export interface TemplateSnapshotSummary {
  id: string;
  device_id: string;
  assignment_id: string | null;
  snapshot_type: SnapshotType;
  snapshot_reason: string | null;
  snapshot_hash: string;
  template_id: string;
  template_code: string;
  template_name: string;
  template_version_id: string;
  version_number: number;
  version_label: string;
  target_template_version_id: string | null;
  target_version_label: string | null;
  sensor_count: number;
  active_sensor_count: number;
  manual_sensor_count: number;
  capability_count: number;
  active_credential_count: number;
  created_by: string | null;
  created_by_name: string | null;
  created_at: string;
  restored_at: string | null;
  restored_by: string | null;
  restored_by_name: string | null;
  restored_count: number;
  can_rollback: boolean;
}

export interface TemplateSnapshotListResponse {
  device_id: string;
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  items: TemplateSnapshotSummary[];
}
