import {
  extractApiErrorMessage,
  formatDateTime,
  formatRelativeTime,
  isForbiddenError,
  parseApiUtcDate,
  shortenId,
} from '../../enrollment/utils/enrollmentUtils';
import type {
  ConnectivityProtocol,
  GatewayTransportProtocol,
  ManagementMethod,
  TemplateCapability,
  TemplateCategory,
} from '../types';

export {
  extractApiErrorMessage,
  formatDateTime,
  formatRelativeTime,
  isForbiddenError,
  parseApiUtcDate,
  shortenId,
};

const TEMPLATE_ADMIN_ROLES = new Set(['Super Admin', 'Org Admin']);
const TEMPLATE_READ_ROLES = new Set(['Super Admin', 'Org Admin', 'Operator']);

export function canManageTemplates(role?: string | null): boolean {
  if (!role) return false;
  return TEMPLATE_ADMIN_ROLES.has(role);
}

export function canReadTemplates(role?: string | null): boolean {
  if (!role) return false;
  return TEMPLATE_READ_ROLES.has(role);
}

export const TEMPLATE_CATEGORY_OPTIONS: Array<{ value: TemplateCategory; label: string; description: string }> = [
  { value: 'INDUSTRIAL', label: 'Industrial', description: 'PLCs, 3D printers, CNCs, energy meters, Modbus/OPC UA equipment.' },
  { value: 'EMBEDDED', label: 'Embedded', description: 'ESP32, STM32, Arduino, and constrained microcontroller nodes.' },
  { value: 'LINUX', label: 'Linux', description: 'Raspberry Pi, IPCs, and edge Linux computers.' },
  { value: 'VIRTUAL', label: 'Virtual', description: 'Simulated equipment or software-defined telemetry nodes.' },
  { value: 'UNCLASSIFIED', label: 'Unclassified', description: 'General-purpose template without hardware classification.' },
];

export const MANAGEMENT_METHOD_OPTIONS: Array<{ value: ManagementMethod; label: string; description: string }> = [
  { value: 'GATEWAY_MANAGED', label: 'Gateway Managed', description: 'Polled or bridged through a LocalIoTCloud edge gateway.' },
  { value: 'VES_MANAGED', label: 'VES Managed', description: 'Managed by the Virtual Equipment Simulator service.' },
  { value: 'SSH_MANAGED', label: 'SSH Managed', description: 'Configured remotely over authenticated SSH.' },
  { value: 'EXTERNALLY_MANAGED', label: 'Externally Managed', description: 'Operated outside the platform; sends telemetry inbound.' },
  { value: 'MANUAL', label: 'Manual', description: 'Manual operator provisioning and configuration.' },
];

export const CONNECTIVITY_PROTOCOL_OPTIONS: Array<{
  value: ConnectivityProtocol;
  label: string;
  industrial: boolean;
  runtimeNote: string;
}> = [
  { value: 'MODBUS_TCP', label: 'Modbus TCP', industrial: true, runtimeNote: 'Primary industrial template protocol (register polling via edge gateway).' },
  { value: 'MODBUS_RTU', label: 'Modbus RTU', industrial: true, runtimeNote: 'Schema-supported serial defaults; runtime polling requires gateway adapter support.' },
  { value: 'OPC_UA', label: 'OPC UA', industrial: true, runtimeNote: 'Schema-supported security defaults; runtime connector is planned separately.' },
  { value: 'MQTT', label: 'MQTT', industrial: false, runtimeNote: 'Operational platform uplink & device telemetry protocol.' },
  { value: 'HTTP', label: 'HTTP', industrial: false, runtimeNote: 'Operational HTTPS telemetry ingestion using X-Device-Key header.' },
  { value: 'COAP', label: 'CoAP', industrial: false, runtimeNote: 'Operational UDP telemetry ingestion using ephemeral session tokens.' },
  { value: 'WEBSOCKET', label: 'WebSocket', industrial: false, runtimeNote: 'Operational bidirectional/inbound WebSocket telemetry protocol.' },
];

export const GATEWAY_TRANSPORT_OPTIONS: Array<{ value: GatewayTransportProtocol; label: string }> = [
  { value: 'MQTT', label: 'MQTT' },
  { value: 'HTTP', label: 'HTTP' },
  { value: 'COAP', label: 'CoAP' },
  { value: 'WEBSOCKET', label: 'WebSocket' },
];

export const SENSOR_DATA_TYPE_OPTIONS = [
  { value: 'number', label: 'Numeric (number)' },
  { value: 'boolean', label: 'Boolean (boolean)' },
  { value: 'string', label: 'Text (string)' },
  { value: 'json', label: 'JSON Object (json)' },
  { value: 'geo', label: 'Coordinates (geo)' },
] as const;

export const SENSOR_TYPE_SUGGESTIONS = [
  'TEMPERATURE',
  'HUMIDITY',
  'PRESSURE',
  'POWER',
  'VOLTAGE',
  'CURRENT',
  'FLOW',
  'LEVEL',
  'SPEED',
  'VIBRATION',
  'STATUS',
  'CUSTOM',
];

export function formatProtocolLabel(protocol?: string | null): string {
  if (!protocol) return '—';
  return protocol.replace(/_/g, ' ');
}

export function isIndustrialProtocol(protocol?: string | null): boolean {
  return protocol === 'MODBUS_TCP' || protocol === 'MODBUS_RTU' || protocol === 'OPC_UA';
}

export function isModbusProtocol(protocol?: string | null): boolean {
  return protocol === 'MODBUS_TCP' || protocol === 'MODBUS_RTU';
}

export function getCapabilityKey(cap: TemplateCapability): string {
  return typeof cap === 'string' ? cap : cap.key;
}

export function formatJsonValue(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'string') return value || '""';
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export function formatRegisterAddress(addr: number): string {
  return String(Math.max(0, addr)).padStart(4, '0');
}
