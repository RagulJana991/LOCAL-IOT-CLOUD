export type DeviceCategory = 'VIRTUAL' | 'EMBEDDED' | 'LINUX' | 'INDUSTRIAL' | 'UNCLASSIFIED';
export type ManagementMethod = 'VES_MANAGED' | 'SSH_MANAGED' | 'GATEWAY_MANAGED' | 'EXTERNALLY_MANAGED' | 'MANUAL';
export type ConnectivityProtocol = 'MQTT' | 'HTTP' | 'COAP' | 'WEBSOCKET' | 'MODBUS_TCP' | 'MODBUS_RTU' | 'OPC_UA';
export type ProtocolConfigProtocol = ConnectivityProtocol | 'SSH';
export type CommunicationMode = 'PUSH' | 'POLLING';
export type GatewayTransportProtocol = 'MQTT' | 'HTTP' | 'COAP' | 'WEBSOCKET';

export interface DeviceBase {
  code: string;
  name: string;
  description?: string;
  device_type?: string;
  device_category?: DeviceCategory;
  management_method?: ManagementMethod;
  connectivity_protocol?: ConnectivityProtocol;
  gateway_transport_protocol?: GatewayTransportProtocol | null;
  communication_mode?: CommunicationMode;
  virtual_config?: Record<string, unknown> | null;
  manufacturer?: string;
  model?: string;
  serial_number?: string;
  firmware_version?: string;
  hardware_version?: string;
  mac_address?: string;
  ip_address?: string;
}

export interface DeviceCreate extends DeviceBase {
  status: string;
}

export interface DeviceUpdate {
  name?: string;
  description?: string;
  device_type?: string;
  device_category?: DeviceCategory;
  management_method?: ManagementMethod;
  connectivity_protocol?: ConnectivityProtocol;
  gateway_transport_protocol?: GatewayTransportProtocol | null;
  communication_mode?: CommunicationMode;
  virtual_config?: Record<string, unknown> | null;
  manufacturer?: string;
  model?: string;
  serial_number?: string;
  firmware_version?: string;
  hardware_version?: string;
  mac_address?: string;
  ip_address?: string;
  status?: string;
}

export interface DeviceResponse extends DeviceBase {
  id: string;
  gateway_id: string;
  status: string;
  last_seen?: string;
  api_key?: string;
  created_at: string;
  updated_at: string;
  is_active: boolean;
}

export type Device = DeviceResponse;

export interface DeviceCredential {
  id: string;
  device_id: string;
  key_id: string;
  name: string;
  created_at: string;
  expires_at?: string;
  is_active: boolean;
  revoked_at?: string;
  api_key?: string;
}

export interface DeviceSummary {
  id: string;
  gateway_id: string;
  code: string;
  name: string;
  status: string;
  device_type?: string;
  device_category?: DeviceCategory;
  management_method?: ManagementMethod;
  connectivity_protocol?: ConnectivityProtocol;
  gateway_transport_protocol?: GatewayTransportProtocol | null;
  communication_mode?: CommunicationMode;
  is_active: boolean;
}

export interface DeviceFilter {
  search?: string;
  status?: string;
  device_type?: string;
  device_category?: DeviceCategory;
  management_method?: ManagementMethod;
  connectivity_protocol?: ConnectivityProtocol;
  page?: number;
  page_size?: number;
}

export interface ProtocolAdapterStatus {
  protocol: string;
  schema_supported: boolean;
  adapter_implemented: boolean;
  runtime_operational: boolean;
  status: 'OPERATIONAL' | 'CONFIG_ONLY' | 'NOT_SUPPORTED' | string;
  direction: string;
  dependencies_present: Record<string, boolean>;
  message: string;
}

export interface DeviceProtocolConfig {
  device_id: string;
  protocol: ProtocolConfigProtocol;
  communication_mode: CommunicationMode;
  gateway_transport_protocol?: GatewayTransportProtocol | null;
  credential_ref?: string | null;
  config: Record<string, any>;
  adapter_status: ProtocolAdapterStatus;
  last_validated_at?: string | null;
  last_validation_status?: string | null;
  last_validation_message?: string | null;
  updated_at?: string | null;
}

export interface DeviceProtocolConfigUpsert {
  protocol: ProtocolConfigProtocol;
  communication_mode: CommunicationMode;
  credential_ref?: string | null;
  config: Record<string, any>;
}

export interface ProtocolValidationResult {
  device_id: string;
  protocol: string;
  valid: boolean;
  adapter_operational: boolean;
  validation_status: string;
  message: string;
  validated_at: string;
}

export interface DeviceProtocolRuntime {
  device_id: string;
  protocol: string;
  gateway_transport_protocol?: string | null;
  connection_state: string;
  northbound_state?: string | null;
  southbound_state?: string | null;
  southbound_details?: {
    protocol?: string | null;
    state?: string | null;
    host?: string | null;
    port?: number | null;
    unit_id?: number | null;
    successful_reads?: number;
    failed_reads?: number;
    last_success_at?: string | null;
    last_failure_at?: string | null;
    last_error?: string | null;
    latency_ms?: number | null;
    updated_at?: string | null;
  };
  integration_verified?: boolean;
  adapter_status: ProtocolAdapterStatus;
  active_ws_sessions: number;
  message_count: number;
  messages_by_protocol: Record<string, number>;
  duplicate_count: number;
  error_count: number;
  last_error?: string | null;
  last_error_at?: string | null;
  last_error_protocol?: string | null;
  last_message_at?: string | null;
  last_heartbeat_at?: string | null;
  last_protocol?: string | null;
  offline_queue_depth?: number | null;
  edge_retransmissions?: number | null;
  edge_error_count?: number | null;
  edge_adapter_state?: string | null;
  edge_reported_at?: string | null;
  unsupported_features: string[];
}

export interface DeviceCapabilityItem {
  capability_key: string;
  display_name: string;
  category: string;
  supported: boolean;
  source: string;
  params_schema?: Record<string, any> | null;
}

export interface DeviceCapabilitiesResponse {
  device_id: string;
  device_category: string;
  management_method: string;
  explicitly_declared: boolean;
  capabilities: DeviceCapabilityItem[];
}

export interface VesProvisionPayload {
  broker_host: string;
  broker_port: number;
  use_tls: boolean;
  sampling_interval_sec: number;
  simulation_profile: string;
  sensor_profiles?: Record<string, any>;
  capabilities?: string[];
}

export interface VesProvisionResult {
  job: {
    id: string;
    device_id: string;
    job_type: string;
    status: string;
    current_step?: string;
    message?: string;
  };
  device_id: string;
  credential_ref?: string | null;
  mapped_sensors: string[];
  capabilities_registered: string[];
  protocol: string;
  telemetry_topic: string;
}

export interface DeviceListResponse {
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  items: DeviceSummary[];
}
