import type {
  ConnectivityProtocol,
  ModbusDataType,
  ModbusFunctionCode,
  ModbusRegisterMapping,
  SensorDataType,
  TemplateMetadataSchema,
  TemplateSensorCreatePayload,
} from '../types';

function isIndustrialProtocol(protocol?: string | null): boolean {
  return protocol === 'MODBUS_TCP' || protocol === 'MODBUS_RTU' || protocol === 'OPC_UA';
}

function isModbusProtocol(protocol?: string | null): boolean {
  return protocol === 'MODBUS_TCP' || protocol === 'MODBUS_RTU';
}

export const TEMPLATE_CODE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$/;
export const VERSION_LABEL_RE = /^[A-Za-z0-9][A-Za-z0-9._+-]{0,49}$/;
export const SENSOR_CODE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{1,19}$/;
export const CAPABILITY_KEY_RE = /^[A-Z0-9][A-Z0-9._:-]{0,59}$/;

export const REGISTER_COUNT_BY_TYPE: Record<ModbusDataType, number> = {
  bool: 1,
  uint16: 1,
  int16: 1,
  uint32: 2,
  int32: 2,
  float32: 2,
};

const FORBIDDEN_SECRET_KEYS = new Set([
  'password',
  'passwd',
  'pwd',
  'mqtt_password',
  'mqtt_secret',
  'secret',
  'enrollment_secret',
  'enrollment_token',
  'private_key',
  'tls_private_key',
  'client_key',
  'ssh_key',
  'passphrase',
  'api_key',
  'apikey',
  'x_api_key',
  'client_secret',
  'access_token',
  'refresh_token',
  'auth_token',
  'bearer_token',
  'authorization',
  'raw_token',
  'token',
  'ssh_password',
  'credential',
  'credentials',
  'device_key',
  'device_secret',
]);

const IDENTITY_FIELD_NAMES = new Set([
  'serial_number',
  'serial',
  'mac_address',
  'mac',
  'ip_address',
  'ip',
  'ipv4',
  'ipv6',
  'hostname',
  'host',
  'device_uuid',
  'external_device_id',
]);

const PEM_RE = /-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/i;
const ENR_TOKEN_RE = /\bliot_enr_[A-Za-z0-9_-]+/;
const JWT_RE = /\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/;
const IPV4_RE = /(?<![A-Za-z0-9.])(?:\d{1,3}\.){3}\d{1,3}(?![A-Za-z0-9.])/;
const MAC_RE = /\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b/;

export function isSecretFieldName(name: string): boolean {
  const norm = name.trim().toLowerCase().replace(/[-\s]+/g, '_');
  if (FORBIDDEN_SECRET_KEYS.has(norm)) return true;
  return [
    'password',
    'passwd',
    'private_key',
    'client_secret',
    'mqtt_secret',
    'device_secret',
    'api_key',
    'apikey',
    'auth_token',
    'access_token',
    'refresh_token',
    'bearer_token',
    'enrollment_token',
    'enrollment_secret',
    'passphrase',
    'credential',
  ].some((tok) => norm.includes(tok));
}

export function isIdentityFieldName(name: string): boolean {
  const norm = name.trim().toLowerCase().replace(/[-\s]+/g, '_');
  return IDENTITY_FIELD_NAMES.has(norm);
}

export function findForbiddenValueReason(value: string): string | null {
  if (PEM_RE.test(value)) return 'Private key material is not permitted in reusable templates.';
  if (ENR_TOKEN_RE.test(value)) return 'Enrollment tokens are not permitted in reusable templates.';
  if (JWT_RE.test(value)) return 'Authentication tokens are not permitted in reusable templates.';
  if (IPV4_RE.test(value)) {
    const matches = value.match(IPV4_RE) ?? [];
    for (const candidate of matches) {
      const octets = candidate.split('.').map(Number);
      if (octets.every((n) => n >= 0 && n <= 255)) {
        return 'Concrete IP addresses are not permitted in reusable templates.';
      }
    }
  }
  if (MAC_RE.test(value)) return 'Concrete MAC addresses are not permitted in reusable templates.';
  return null;
}

export function getDefaultProtocolConfig(protocol: ConnectivityProtocol): Record<string, unknown> {
  switch (protocol) {
    case 'MODBUS_TCP':
      return {
        port: 502,
        function_code: 3,
        polling_interval_sec: 5,
        timeout_ms: 2000,
        retries: 2,
        word_order: 'big',
        byte_order: 'big',
        register_base: 0,
        zero_based_addressing: true,
        uplink_protocol: 'MQTT',
      };
    case 'MODBUS_RTU':
      return {
        baud_rate: 9600,
        parity: 'N',
        stop_bits: 1,
        data_bits: 8,
        function_code: 3,
        polling_interval_sec: 5,
        timeout_ms: 2000,
        retries: 2,
        word_order: 'big',
        byte_order: 'big',
        uplink_protocol: 'MQTT',
      };
    case 'OPC_UA':
      return {
        security_policy: 'Basic256Sha256',
        security_mode: 'SignAndEncrypt',
        auth_type: 'certificate_ref',
        polling_interval_sec: 5,
        timeout_ms: 5000,
        uplink_protocol: 'MQTT',
      };
    case 'MQTT':
      return {
        broker_port: 8883,
        use_tls: true,
        qos: 1,
        keepalive_seconds: 60,
      };
    case 'HTTP':
      return {
        request_path_template: '/api/v1/devices/{device_id}/telemetry',
        auth_method: 'api_key_header',
        use_tls: true,
        verify_tls: true,
        reporting_interval_sec: 10,
        timeout_sec: 10,
        retry_max_attempts: 3,
        heartbeat_interval_sec: 30,
      };
    case 'COAP':
      return {
        udp_port: 5683,
        resource_uri: '/telemetry',
        security_mode: 'session_hmac',
        message_type: 'CON',
        ack_timeout_sec: 2.0,
        max_retransmits: 4,
        reporting_interval_sec: 10,
        heartbeat_interval_sec: 30,
      };
    case 'WEBSOCKET':
      return {
        direction: 'inbound',
        auth_method: 'ticket',
        reconnect_interval_sec: 5,
        verify_tls: true,
        heartbeat_interval_sec: 30,
        ack_timeout_sec: 5,
      };
  }
}

export function validateSensorDraft(
  sensor: TemplateSensorCreatePayload,
  versionProtocol: ConnectivityProtocol
): Record<string, string> {
  const errors: Record<string, string> = {};
  const code = (sensor.code ?? '').trim().toUpperCase();
  if (!SENSOR_CODE_RE.test(code)) {
    errors.code = 'Code must be 2–20 chars (letters, digits, ., _, -).';
  }
  const name = (sensor.name ?? '').trim();
  if (name.length < 2 || name.length > 150) {
    errors.name = 'Name must be 2–150 characters.';
  }
  const dataType: SensorDataType = sensor.data_type ?? 'number';
  const hasMin = sensor.min_value !== null && sensor.min_value !== undefined && !Number.isNaN(sensor.min_value);
  const hasMax = sensor.max_value !== null && sensor.max_value !== undefined && !Number.isNaN(sensor.max_value);
  if ((hasMin || hasMax) && dataType !== 'number') {
    errors.min_value = 'Min/Max bounds are only supported for numeric sensors.';
  }
  if (hasMin && hasMax && (sensor.min_value as number) > (sensor.max_value as number)) {
    errors.min_value = 'Minimum value must be ≤ maximum value.';
  }
  const scale = sensor.calibration_scale ?? 1;
  if (!Number.isFinite(scale) || scale === 0) {
    errors.calibration_scale = 'Calibration scale must be finite and non-zero.';
  }
  const offset = sensor.calibration_offset ?? 0;
  if (!Number.isFinite(offset)) {
    errors.calibration_offset = 'Calibration offset must be a finite number.';
  }
  if (
    sensor.sampling_interval !== null &&
    sensor.sampling_interval !== undefined &&
    (sensor.sampling_interval < 1 || sensor.sampling_interval > 86400)
  ) {
    errors.sampling_interval = 'Sampling interval must be between 1 and 86,400 seconds.';
  }
  if (sensor.display_order !== undefined && sensor.display_order < 0) {
    errors.display_order = 'Display order must be non-negative.';
  }

  if (sensor.default_value !== null && sensor.default_value !== undefined && sensor.default_value !== '') {
    const valErr = findForbiddenValueReason(sensor.default_value);
    if (valErr) {
      errors.default_value = valErr;
    } else if (dataType === 'number') {
      const n = Number(sensor.default_value);
      if (!Number.isFinite(n)) {
        errors.default_value = 'Default value must be a valid number.';
      } else {
        if (hasMin && n < (sensor.min_value as number)) {
          errors.default_value = 'Default value must be ≥ minimum value.';
        }
        if (hasMax && n > (sensor.max_value as number)) {
          errors.default_value = 'Default value must be ≤ maximum value.';
        }
      }
    } else if (dataType === 'boolean') {
      if (!['true', 'false', '1', '0'].includes(sensor.default_value.trim().toLowerCase())) {
        errors.default_value = 'Use true, false, 1, or 0 for boolean default.';
      }
    } else if (dataType === 'json') {
      try {
        JSON.parse(sensor.default_value);
      } catch {
        errors.default_value = 'Default value must be valid JSON.';
      }
    }
  }

  if (sensor.register_mapping) {
    const rmErrs = validateRegisterMapping(sensor.register_mapping, versionProtocol);
    Object.assign(errors, rmErrs);
  }

  return errors;
}

export function validateRegisterMapping(
  mapping: ModbusRegisterMapping,
  versionProtocol: ConnectivityProtocol
): Record<string, string> {
  const errors: Record<string, string> = {};
  if (!isIndustrialProtocol(versionProtocol)) {
    errors.register_mapping = `Register mappings are not supported for ${versionProtocol}.`;
    return errors;
  }
  if (mapping.protocol !== versionProtocol) {
    errors.register_mapping = `Mapping protocol (${mapping.protocol}) must match version protocol (${versionProtocol}).`;
  }
  if (!Number.isInteger(mapping.unit_id) || mapping.unit_id < 1 || mapping.unit_id > 247) {
    errors.unit_id = 'Unit ID must be between 1 and 247.';
  }
  const fc: ModbusFunctionCode = mapping.function_code;
  if (![1, 2, 3, 4].includes(fc)) {
    errors.function_code = 'Function code must be 1, 2, 3, or 4.';
  }
  if (!Number.isInteger(mapping.register_address) || mapping.register_address < 0 || mapping.register_address > 65535) {
    errors.register_address = 'Register address must be between 0 and 65535.';
  }
  if (!Number.isInteger(mapping.register_offset) || mapping.register_offset < 0 || mapping.register_offset > 65535) {
    errors.register_offset = 'Register offset must be between 0 and 65535.';
  }
  const expectedCount = REGISTER_COUNT_BY_TYPE[mapping.data_type];
  if (mapping.register_count !== expectedCount) {
    errors.register_count = `${mapping.data_type.toUpperCase()} requires exactly ${expectedCount} register(s).`;
  }
  if (isModbusProtocol(versionProtocol)) {
    if ((fc === 1 || fc === 2) && mapping.data_type !== 'bool') {
      errors.data_type = `Function code ${fc} only supports BOOL data type.`;
    }
    if ((fc === 3 || fc === 4) && mapping.data_type === 'bool') {
      errors.data_type = `Function code ${fc} does not support BOOL; use FC 1 or 2.`;
    }
  }
  const end = mapping.register_address + mapping.register_offset + mapping.register_count - 1;
  if (end > 65535) {
    errors.register_address = 'Effective register range exceeds 65535.';
  }
  if (!Number.isFinite(mapping.scale) || mapping.scale === 0) {
    errors.scale = 'Register scale must be finite and non-zero.';
  }
  if (!Number.isFinite(mapping.offset)) {
    errors.offset = 'Register offset must be a finite number.';
  }
  if (
    mapping.polling_interval_sec !== null &&
    mapping.polling_interval_sec !== undefined &&
    (mapping.polling_interval_sec < 1 || mapping.polling_interval_sec > 86400)
  ) {
    errors.polling_interval_sec = 'Polling interval must be between 1 and 86,400 seconds.';
  }
  return errors;
}

export interface RegisterAllocationSlot {
  address: number;
  unitId: number;
  functionCode: ModbusFunctionCode;
  sensorCode: string | null;
  dataType?: ModbusDataType;
  startAddress?: number;
  count?: number;
  conflict: boolean;
  conflictWith?: string[];
  part?: 'single' | 'start' | 'end' | 'middle';
}

export interface RegisterBankAnalysis {
  unitId: number;
  functionCode: ModbusFunctionCode;
  slots: RegisterAllocationSlot[];
  conflicts: string[];
  occupiedCount: number;
}

export function analyzeRegisterAllocations(
  sensors: Array<{ code: string; register_mapping?: ModbusRegisterMapping | null }>
): RegisterBankAnalysis[] {
  const byBank = new Map<string, { unitId: number; functionCode: ModbusFunctionCode; entries: Array<{ code: string; start: number; end: number; count: number; dataType: ModbusDataType }> }>();

  for (const s of sensors) {
    const rm = s.register_mapping;
    if (!rm || (rm.protocol !== 'MODBUS_TCP' && rm.protocol !== 'MODBUS_RTU')) continue;
    const key = `${rm.unit_id}:${rm.function_code}`;
    const start = rm.register_address + (rm.register_offset ?? 0);
    const count = Math.max(1, rm.register_count ?? 1);
    const end = start + count - 1;
    if (!byBank.has(key)) {
      byBank.set(key, { unitId: rm.unit_id, functionCode: rm.function_code, entries: [] });
    }
    byBank.get(key)!.entries.push({
      code: s.code,
      start,
      end,
      count,
      dataType: rm.data_type,
    });
  }

  const banks: RegisterBankAnalysis[] = [];
  for (const bank of byBank.values()) {
    const sorted = [...bank.entries].sort((a, b) => a.start - b.start || a.end - b.end);
    const conflicts: string[] = [];
    const slotOwners = new Map<number, typeof sorted>();

    let minAddr = Infinity;
    let maxAddr = -Infinity;
    for (const e of sorted) {
      minAddr = Math.min(minAddr, e.start);
      maxAddr = Math.max(maxAddr, e.end);
      for (let addr = e.start; addr <= Math.min(e.end, e.start + 63); addr++) {
        const list = slotOwners.get(addr) ?? [];
        list.push(e);
        slotOwners.set(addr, list);
      }
    }

    for (let i = 1; i < sorted.length; i++) {
      const prev = sorted[i - 1];
      const curr = sorted[i];
      if (curr.start <= prev.end) {
        conflicts.push(
          `Unit ${bank.unitId}, FC ${bank.functionCode}: '${prev.code}' (${prev.start}..${prev.end}) overlaps '${curr.code}' (${curr.start}..${curr.end}).`
        );
      }
    }

    const displayStart = Math.max(0, minAddr === Infinity ? 0 : minAddr);
    const displayEnd = Math.min(
      Math.max(displayStart + 6, maxAddr + 2),
      displayStart + 63
    );

    const slots: RegisterAllocationSlot[] = [];
    for (let addr = displayStart; addr <= displayEnd; addr++) {
      const owners = slotOwners.get(addr) ?? [];
      if (owners.length === 0) {
        slots.push({
          address: addr,
          unitId: bank.unitId,
          functionCode: bank.functionCode,
          sensorCode: null,
          conflict: false,
        });
      } else {
        const primary = owners[0];
        const part: RegisterAllocationSlot['part'] =
          primary.count === 1
            ? 'single'
            : addr === primary.start
            ? 'start'
            : addr === primary.end
            ? 'end'
            : 'middle';
        slots.push({
          address: addr,
          unitId: bank.unitId,
          functionCode: bank.functionCode,
          sensorCode: owners.map((o) => o.code).join(' / '),
          dataType: primary.dataType,
          startAddress: primary.start,
          count: primary.count,
          conflict: owners.length > 1,
          conflictWith: owners.length > 1 ? owners.map((o) => o.code) : undefined,
          part,
        });
      }
    }

    banks.push({
      unitId: bank.unitId,
      functionCode: bank.functionCode,
      slots,
      conflicts,
      occupiedCount: slotOwners.size,
    });
  }

  return banks;
}

export function validateMetadataSchemaDraft(schema: TemplateMetadataSchema | null | undefined): string[] {
  if (!schema) return [];
  const errors: string[] = [];
  const props = schema.properties ?? {};
  for (const [key, spec] of Object.entries(props)) {
    if (!key.trim()) {
      errors.push('Metadata property name cannot be empty.');
      continue;
    }
    if (isSecretFieldName(key)) {
      errors.push(`Secret or credential property '${key}' is forbidden in metadata definitions.`);
    }
    if (isIdentityFieldName(key)) {
      for (const forbidden of ['default', 'const', 'enum', 'examples']) {
        if (forbidden in spec && spec[forbidden] !== undefined) {
          errors.push(`Identity field '${key}' cannot embed concrete '${forbidden}' values.`);
        }
      }
    }
    if (typeof spec.description === 'string') {
      const reason = findForbiddenValueReason(spec.description);
      if (reason) errors.push(`Metadata '${key}' description: ${reason}`);
    }
  }
  return errors;
}

export function countAllocatedRegisters(
  sensors: Array<{ register_mapping?: ModbusRegisterMapping | null }>
): number {
  let total = 0;
  for (const s of sensors) {
    if (s.register_mapping) {
      total += Math.max(1, s.register_mapping.register_count ?? 1);
    }
  }
  return total;
}
