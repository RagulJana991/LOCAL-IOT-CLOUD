import type {
  ModbusDataType,
  ModbusFunctionCode,
  ModbusOrder,
  ModbusRegisterMapping,
  SensorDataType,
  TemplateSensorCreatePayload,
  TemplateSensorUpdatePayload,
} from '../types';

/**
 * Exact allowlist of keys accepted by backend Pydantic schemas:
 * - TemplateSensorCreate (StrictRequestSchema, extra="forbid")
 * - TemplateSensorUpdate (StrictRequestSchema, extra="forbid")
 *
 * UI/server-managed fields (id, localKey, template_version_id, is_active,
 * created_at, updated_at, etc.) are strictly excluded.
 */
export const ALLOWED_TEMPLATE_SENSOR_FIELDS = [
  'code',
  'name',
  'sensor_type',
  'unit',
  'data_type',
  'min_value',
  'max_value',
  'default_value',
  'sampling_interval',
  'calibration_scale',
  'calibration_offset',
  'register_mapping',
  'is_required',
  'display_order',
] as const;

export const ALLOWED_MODBUS_REGISTER_MAPPING_FIELDS = [
  'protocol',
  'unit_id',
  'function_code',
  'register_address',
  'register_offset',
  'register_count',
  'data_type',
  'word_order',
  'byte_order',
  'scale',
  'offset',
  'polling_interval_sec',
] as const;

const hasOwn = (obj: object, key: string): boolean =>
  Object.prototype.hasOwnProperty.call(obj, key);

export interface ParsedNumberResult {
  empty: boolean;
  valid: boolean;
  value: number | null;
}

/**
 * Parse a decimal/floating-point numeric input string without integer truncation.
 * Preserves fractional values like "0.01", "0.1", "0", "-1.5".
 */
export function parseDecimalInput(raw: string): ParsedNumberResult {
  const trimmed = raw.trim();
  if (trimmed === '') {
    return { empty: true, valid: true, value: null };
  }
  const num = Number(trimmed);
  if (!Number.isFinite(num)) {
    return { empty: false, valid: false, value: null };
  }
  return { empty: false, valid: true, value: num };
}

/**
 * Parse a strict integer input string (e.g., register_address, unit_id).
 * Rejects decimals such as "1.5" or non-numeric strings.
 */
export function parseIntegerInput(raw: string): ParsedNumberResult {
  const trimmed = raw.trim();
  if (trimmed === '') {
    return { empty: true, valid: true, value: null };
  }
  if (!/^-?\d+$/.test(trimmed)) {
    return { empty: false, valid: false, value: null };
  }
  const num = Number(trimmed);
  if (!Number.isSafeInteger(num)) {
    return { empty: false, valid: false, value: null };
  }
  return { empty: false, valid: true, value: num };
}

/**
 * Convert a possibly null/undefined numeric value into controlled input text.
 * Preserves 0, 0.01, 0.1 verbatim.
 */
export function formatNumericInputValue(value: number | null | undefined): string {
  if (value === null || value === undefined) return '';
  return String(value);
}

/**
 * Build a strictly allowlisted ModbusRegisterMapping object matching the backend
 * `ModbusRegisterMapping` schema and `validate_modbus_register_mapping`.
 *
 * Preserves explicit 0, 0.01, 0.1, 1, and explicit `null` for `polling_interval_sec`.
 */
export function buildModbusRegisterMappingPayload(
  mapping: ModbusRegisterMapping | null | undefined
): ModbusRegisterMapping | null | undefined {
  if (mapping === undefined) return undefined;
  if (mapping === null) return null;

  const source = mapping as unknown as Record<string, unknown>;
  const payload: ModbusRegisterMapping = {
    protocol: source.protocol as 'MODBUS_TCP' | 'MODBUS_RTU' | 'OPC_UA',
    unit_id: source.unit_id as number,
    function_code: source.function_code as ModbusFunctionCode,
    register_address: source.register_address as number,
    register_offset: source.register_offset as number,
    register_count: source.register_count as number,
    data_type: source.data_type as ModbusDataType,
    word_order: source.word_order as ModbusOrder,
    byte_order: source.byte_order as ModbusOrder,
    scale: source.scale as number,
    offset: source.offset as number,
  };

  if (hasOwn(source, 'polling_interval_sec') && source.polling_interval_sec !== undefined) {
    payload.polling_interval_sec = source.polling_interval_sec as number | null;
  }

  return payload;
}

/**
 * Build a strictly allowlisted payload for POST /template-versions/{version_id}/sensors.
 * Excludes id, localKey, template_version_id, created_at, updated_at, is_active,
 * and any other unsupported fields.
 */
export function buildTemplateSensorCreatePayload(
  input: TemplateSensorCreatePayload
): TemplateSensorCreatePayload {
  const source = input as unknown as Record<string, unknown>;
  const payload: TemplateSensorCreatePayload = {
    code: typeof source.code === 'string' ? source.code.trim().toUpperCase() : '',
    name: typeof source.name === 'string' ? source.name.trim() : '',
  };

  if (hasOwn(source, 'sensor_type') && source.sensor_type !== undefined) {
    payload.sensor_type =
      typeof source.sensor_type === 'string'
        ? source.sensor_type.trim().toUpperCase() || 'CUSTOM'
        : (source.sensor_type as string);
  }

  if (hasOwn(source, 'unit') && source.unit !== undefined) {
    payload.unit =
      typeof source.unit === 'string' ? source.unit.trim() || null : (source.unit as string | null);
  }

  if (hasOwn(source, 'data_type') && source.data_type !== undefined) {
    payload.data_type = source.data_type as SensorDataType;
  }

  if (hasOwn(source, 'min_value') && source.min_value !== undefined) {
    payload.min_value = source.min_value as number | null;
  }

  if (hasOwn(source, 'max_value') && source.max_value !== undefined) {
    payload.max_value = source.max_value as number | null;
  }

  if (hasOwn(source, 'default_value') && source.default_value !== undefined) {
    payload.default_value =
      typeof source.default_value === 'string'
        ? source.default_value.trim() || null
        : (source.default_value as string | null);
  }

  if (hasOwn(source, 'sampling_interval') && source.sampling_interval !== undefined) {
    payload.sampling_interval = source.sampling_interval as number | null;
  }

  if (hasOwn(source, 'calibration_scale') && source.calibration_scale !== undefined) {
    payload.calibration_scale = source.calibration_scale as number;
  }

  if (hasOwn(source, 'calibration_offset') && source.calibration_offset !== undefined) {
    payload.calibration_offset = source.calibration_offset as number;
  }

  if (hasOwn(source, 'register_mapping') && source.register_mapping !== undefined) {
    payload.register_mapping = buildModbusRegisterMappingPayload(
      source.register_mapping as ModbusRegisterMapping | null
    );
  }

  if (hasOwn(source, 'is_required') && source.is_required !== undefined) {
    payload.is_required = source.is_required as boolean;
  }

  if (hasOwn(source, 'display_order') && source.display_order !== undefined) {
    payload.display_order = source.display_order as number;
  }

  return payload;
}

/**
 * Build a strictly allowlisted PATCH payload for PATCH /template-sensors/{sensor_id}.
 *
 * PATCH semantics:
 * - Only allowlisted fields explicitly present and !== undefined are included.
 * - Explicit `null` values are preserved where supported.
 * - Valid `false` and `0` values are preserved.
 * - UI/server-managed fields (id, localKey, template_version_id, created_at,
 *   updated_at, is_active, etc.) are always excluded.
 */
export function buildTemplateSensorUpdatePayload(
  input: TemplateSensorUpdatePayload
): TemplateSensorUpdatePayload {
  const source = input as unknown as Record<string, unknown>;
  const payload: TemplateSensorUpdatePayload = {};

  if (hasOwn(source, 'code') && source.code !== undefined) {
    payload.code =
      typeof source.code === 'string' ? source.code.trim().toUpperCase() : (source.code as string);
  }

  if (hasOwn(source, 'name') && source.name !== undefined) {
    payload.name =
      typeof source.name === 'string' ? source.name.trim() : (source.name as string);
  }

  if (hasOwn(source, 'sensor_type') && source.sensor_type !== undefined) {
    payload.sensor_type =
      typeof source.sensor_type === 'string'
        ? source.sensor_type.trim().toUpperCase()
        : (source.sensor_type as string);
  }

  if (hasOwn(source, 'unit') && source.unit !== undefined) {
    payload.unit =
      typeof source.unit === 'string' ? source.unit.trim() || null : (source.unit as string | null);
  }

  if (hasOwn(source, 'data_type') && source.data_type !== undefined) {
    payload.data_type = source.data_type as SensorDataType;
  }

  if (hasOwn(source, 'min_value') && source.min_value !== undefined) {
    payload.min_value = source.min_value as number | null;
  }

  if (hasOwn(source, 'max_value') && source.max_value !== undefined) {
    payload.max_value = source.max_value as number | null;
  }

  if (hasOwn(source, 'default_value') && source.default_value !== undefined) {
    payload.default_value =
      typeof source.default_value === 'string'
        ? source.default_value.trim() || null
        : (source.default_value as string | null);
  }

  if (hasOwn(source, 'sampling_interval') && source.sampling_interval !== undefined) {
    payload.sampling_interval = source.sampling_interval as number | null;
  }

  if (hasOwn(source, 'calibration_scale') && source.calibration_scale !== undefined) {
    payload.calibration_scale = source.calibration_scale as number;
  }

  if (hasOwn(source, 'calibration_offset') && source.calibration_offset !== undefined) {
    payload.calibration_offset = source.calibration_offset as number;
  }

  if (hasOwn(source, 'register_mapping') && source.register_mapping !== undefined) {
    payload.register_mapping = buildModbusRegisterMappingPayload(
      source.register_mapping as ModbusRegisterMapping | null
    );
  }

  if (hasOwn(source, 'is_required') && source.is_required !== undefined) {
    payload.is_required = source.is_required as boolean;
  }

  if (hasOwn(source, 'display_order') && source.display_order !== undefined) {
    payload.display_order = source.display_order as number;
  }

  return payload;
}

/**
 * Build a minimal mapping-only PATCH payload so unrelated sensor properties
 * (name, unit, calibration_scale, calibration_offset, etc.) are never overwritten.
 */
export function buildRegisterMappingPatchPayload(
  mapping: ModbusRegisterMapping | null
): TemplateSensorUpdatePayload {
  return buildTemplateSensorUpdatePayload({ register_mapping: mapping });
}

function areRegisterMappingsEqual(
  a: ModbusRegisterMapping | null | undefined,
  b: ModbusRegisterMapping | null | undefined
): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  const cleanA = buildModbusRegisterMappingPayload(a) as unknown as Record<string, unknown>;
  const cleanB = buildModbusRegisterMappingPayload(b) as unknown as Record<string, unknown>;
  return ALLOWED_MODBUS_REGISTER_MAPPING_FIELDS.every(
    (key) => cleanA[key] === cleanB[key]
  );
}

/**
 * Compute a minimal PATCH diff between an existing sensor snapshot and the
 * edited sensor payload. Only changed allowlisted fields are included.
 */
export function buildTemplateSensorPatchDiff(
  original: TemplateSensorCreatePayload,
  updated: TemplateSensorCreatePayload
): TemplateSensorUpdatePayload {
  const cleanOriginal = buildTemplateSensorCreatePayload(original);
  const cleanUpdated = buildTemplateSensorCreatePayload(updated);
  const diff: Record<string, unknown> = {};

  for (const field of ALLOWED_TEMPLATE_SENSOR_FIELDS) {
    if (!hasOwn(cleanUpdated, field) || cleanUpdated[field] === undefined) {
      continue;
    }
    if (field === 'register_mapping') {
      if (!areRegisterMappingsEqual(cleanOriginal.register_mapping, cleanUpdated.register_mapping)) {
        diff.register_mapping = cleanUpdated.register_mapping;
      }
      continue;
    }
    const prevVal = cleanOriginal[field];
    const nextVal = cleanUpdated[field];
    if (!Object.is(prevVal, nextVal)) {
      diff[field] = nextVal;
    }
  }

  return diff as TemplateSensorUpdatePayload;
}
