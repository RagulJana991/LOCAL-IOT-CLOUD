import assert from 'node:assert/strict';
import { describe, it } from 'node:test';
import {
  analyzeRegisterAllocations,
  countAllocatedRegisters,
  findForbiddenValueReason,
  getDefaultProtocolConfig,
  isSecretFieldName,
  validateMetadataSchemaDraft,
  validateRegisterMapping,
  validateSensorDraft,
} from './templateValidation.ts';
import type { ModbusRegisterMapping } from '../types/index.ts';

describe('templateValidation — security boundaries', () => {
  it('blocks secret and credential field names', () => {
    assert.equal(isSecretFieldName('password'), true);
    assert.equal(isSecretFieldName('mqtt_secret'), true);
    assert.equal(isSecretFieldName('api_key'), true);
    assert.equal(isSecretFieldName('enrollment_token'), true);
    assert.equal(isSecretFieldName('private_key'), true);
    assert.equal(isSecretFieldName('serial_number'), false);
    assert.equal(isSecretFieldName('nozzle_diameter_mm'), false);
  });

  it('blocks embedded IPs, MACs, private keys, and tokens in values', () => {
    assert.ok(findForbiddenValueReason('150.50.170.1'));
    assert.ok(findForbiddenValueReason('Connect to 192.168.1.25:502'));
    assert.ok(findForbiddenValueReason('AA:BB:CC:DD:EE:FF'));
    assert.ok(findForbiddenValueReason('-----BEGIN PRIVATE KEY-----'));
    assert.ok(findForbiddenValueReason('liot_enr_abc123_secret'));
    assert.equal(findForbiddenValueReason('Industrial 3D printer monitoring'), null);
  });

  it('allows serial_number schema definition without concrete values', () => {
    assert.deepEqual(
      validateMetadataSchemaDraft({
        type: 'object',
        properties: {
          serial_number: { type: 'string', description: 'Equipment serial number' },
          nozzle_diameter_mm: { type: 'number', minimum: 0.1 },
        },
      }),
      []
    );
    const badDefault = validateMetadataSchemaDraft({
      type: 'object',
      properties: { serial_number: { type: 'string', default: 'SN-12345' } },
    });
    assert.equal(badDefault.length, 1);
    const badSecret = validateMetadataSchemaDraft({
      type: 'object',
      properties: { api_key: { type: 'string' } },
    });
    assert.equal(badSecret.length, 1);
  });

  it('provides schema-safe default protocol configs without host/ip/unit_id', () => {
    const mb = getDefaultProtocolConfig('MODBUS_TCP');
    assert.equal('host' in mb, false);
    assert.equal('ip_address' in mb, false);
    assert.equal('unit_id' in mb, false);
    assert.equal(mb.port, 502);
    assert.equal(mb.polling_interval_sec, 5);
  });
});

describe('templateValidation — sensors & Modbus register allocation', () => {
  it('validates sensor bounds, calibration scale, and default values', () => {
    const bad = validateSensorDraft(
      {
        code: 'NOZZLE_TEMP',
        name: 'Nozzle Temperature',
        data_type: 'number',
        min_value: 300,
        max_value: 100,
        default_value: '500',
        calibration_scale: 0,
        sampling_interval: 0,
        display_order: -1,
      },
      'MODBUS_TCP'
    );
    assert.ok(bad.min_value);
    assert.ok(bad.calibration_scale);
    assert.ok(bad.sampling_interval);
    assert.ok(bad.display_order);

    const ok = validateSensorDraft(
      {
        code: 'NOZZLE_TEMP',
        name: 'Nozzle Temperature',
        data_type: 'number',
        min_value: 0,
        max_value: 350,
        default_value: '25',
        calibration_scale: 1,
        calibration_offset: 0,
        sampling_interval: 5,
        display_order: 1,
      },
      'MODBUS_TCP'
    );
    assert.deepEqual(ok, {});
  });

  it('rejects incompatible Modbus register count, FC, and overflow', () => {
    const badFloat: ModbusRegisterMapping = {
      protocol: 'MODBUS_TCP',
      unit_id: 1,
      function_code: 3,
      register_address: 2,
      register_offset: 0,
      register_count: 1,
      data_type: 'float32',
      word_order: 'big',
      byte_order: 'big',
      scale: 1,
      offset: 0,
    };
    assert.ok(validateRegisterMapping(badFloat, 'MODBUS_TCP').register_count);

    const badFc: ModbusRegisterMapping = {
      ...badFloat,
      data_type: 'bool',
      register_count: 1,
      function_code: 3,
    };
    assert.ok(validateRegisterMapping(badFc, 'MODBUS_TCP').data_type);

    const badOverflow: ModbusRegisterMapping = {
      ...badFloat,
      data_type: 'uint16',
      register_count: 1,
      register_address: 65535,
      register_offset: 1,
    };
    assert.ok(validateRegisterMapping(badOverflow, 'MODBUS_TCP').register_address);
  });

  it('builds 3D printer visual register allocation and detects overlaps', () => {
    const sensors: Array<{ code: string; register_mapping: ModbusRegisterMapping }> = [
      {
        code: 'NOZZLE_TEMP',
        register_mapping: {
          protocol: 'MODBUS_TCP', unit_id: 1, function_code: 3,
          register_address: 0, register_offset: 0, register_count: 1,
          data_type: 'uint16', word_order: 'big', byte_order: 'big', scale: 0.1, offset: 0,
        },
      },
      {
        code: 'BED_TEMP',
        register_mapping: {
          protocol: 'MODBUS_TCP', unit_id: 1, function_code: 3,
          register_address: 1, register_offset: 0, register_count: 1,
          data_type: 'uint16', word_order: 'big', byte_order: 'big', scale: 0.1, offset: 0,
        },
      },
      {
        code: 'POWER',
        register_mapping: {
          protocol: 'MODBUS_TCP', unit_id: 1, function_code: 3,
          register_address: 2, register_offset: 0, register_count: 2,
          data_type: 'float32', word_order: 'big', byte_order: 'big', scale: 1, offset: 0,
        },
      },
      {
        code: 'PRINT_PROGRESS',
        register_mapping: {
          protocol: 'MODBUS_TCP', unit_id: 1, function_code: 3,
          register_address: 4, register_offset: 0, register_count: 1,
          data_type: 'uint16', word_order: 'big', byte_order: 'big', scale: 0.1, offset: 0,
        },
      },
    ];
    assert.equal(countAllocatedRegisters(sensors), 5);
    const banks = analyzeRegisterAllocations(sensors);
    assert.equal(banks.length, 1);
    assert.equal(banks[0].conflicts.length, 0);
    assert.equal(banks[0].occupiedCount, 5);
    assert.equal(banks[0].slots[2].part, 'start');
    assert.equal(banks[0].slots[3].part, 'end');
    assert.equal(banks[0].slots[5].sensorCode, null);

    // Add overlapping sensor at address 3
    const withConflict = [
      ...sensors,
      {
        code: 'OVERLAP',
        register_mapping: {
          protocol: 'MODBUS_TCP' as const, unit_id: 1, function_code: 3 as const,
          register_address: 3, register_offset: 0, register_count: 1,
          data_type: 'uint16' as const, word_order: 'big' as const, byte_order: 'big' as const, scale: 1, offset: 0,
        },
      },
    ];
    const conflictBanks = analyzeRegisterAllocations(withConflict);
    assert.equal(conflictBanks[0].conflicts.length, 1);
    assert.equal(conflictBanks[0].slots[3].conflict, true);
  });
});
