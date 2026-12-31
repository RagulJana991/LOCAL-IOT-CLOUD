import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, it } from 'node:test';
import {
  ALLOWED_MODBUS_REGISTER_MAPPING_FIELDS,
  ALLOWED_TEMPLATE_SENSOR_FIELDS,
  buildModbusRegisterMappingPayload,
  buildRegisterMappingPatchPayload,
  buildTemplateSensorCreatePayload,
  buildTemplateSensorPatchDiff,
  buildTemplateSensorUpdatePayload,
  formatNumericInputValue,
  parseDecimalInput,
  parseIntegerInput,
} from './templateSensorPayload.ts';
import {
  extractResponseErrorDetail,
  formatValidationErrorDetails,
} from './templateApiError.ts';
import { validateRegisterMapping } from './templateValidation.ts';
import type {
  ModbusRegisterMapping,
  TemplateSensorCreatePayload,
  TemplateSensorUpdatePayload,
} from '../types/index.ts';

const BASE_MAPPING: ModbusRegisterMapping = {
  protocol: 'MODBUS_TCP',
  unit_id: 1,
  function_code: 3,
  register_address: 0,
  register_offset: 0,
  register_count: 1,
  data_type: 'uint16',
  word_order: 'big',
  byte_order: 'big',
  scale: 0.01,
  offset: 0,
  polling_interval_sec: 5,
};

const BASE_SENSOR: TemplateSensorCreatePayload = {
  code: 'NOZZLE_TEMP',
  name: 'Nozzle Temperature',
  sensor_type: 'TEMPERATURE',
  unit: '°C',
  data_type: 'number',
  min_value: 0,
  max_value: 350,
  default_value: '25',
  sampling_interval: 5,
  calibration_scale: 1,
  calibration_offset: 0,
  register_mapping: BASE_MAPPING,
  is_required: true,
  display_order: 0,
};

describe('templateSensorPayload — strict allowlist serialization', () => {
  it('1. excludes editor-only and server-managed properties from PATCH', () => {
    const dirtyEditorObject = {
      ...BASE_SENSOR,
      id: 'sensor-uuid-123',
      localKey: 'local-key-456',
      template_version_id: 'version-uuid-789',
      is_active: true,
      created_at: '2026-12-30T00:00:00Z',
      updated_at: '2026-12-30T00:00:00Z',
      unexpected_ui_flag: true,
      register_mapping: {
        ...BASE_MAPPING,
        localKey: 'nested-ui-key',
        id: 'nested-id',
      },
    } as unknown as TemplateSensorUpdatePayload;

    const patch = buildTemplateSensorUpdatePayload(dirtyEditorObject);
    for (const forbidden of [
      'id',
      'localKey',
      'template_version_id',
      'is_active',
      'created_at',
      'updated_at',
      'unexpected_ui_flag',
    ]) {
      assert.equal(forbidden in patch, false, `PATCH must exclude '${forbidden}'`);
    }
    for (const key of Object.keys(patch)) {
      assert.ok(
        (ALLOWED_TEMPLATE_SENSOR_FIELDS as readonly string[]).includes(key),
        `Unexpected PATCH field: ${key}`
      );
    }
    assert.ok(patch.register_mapping);
    for (const key of Object.keys(patch.register_mapping)) {
      assert.ok(
        (ALLOWED_MODBUS_REGISTER_MAPPING_FIELDS as readonly string[]).includes(key),
        `Unexpected nested register_mapping field: ${key}`
      );
    }
  });

  it('2. excludes editor-only and server-managed properties from POST', () => {
    const dirtyEditorObject = {
      ...BASE_SENSOR,
      code: '  bed_temp  ',
      name: '  Bed Temperature  ',
      unit: '  °C  ',
      id: 'sensor-uuid-123',
      localKey: 'local-key-456',
      template_version_id: 'version-uuid-789',
      is_active: true,
      created_at: '2026-12-30T00:00:00Z',
      updated_at: '2026-12-30T00:00:00Z',
      extra_field: 'nope',
      register_mapping: {
        ...BASE_MAPPING,
        ui_selected: true,
      },
    } as unknown as TemplateSensorCreatePayload;

    const created = buildTemplateSensorCreatePayload(dirtyEditorObject);
    assert.equal(created.code, 'BED_TEMP');
    assert.equal(created.name, 'Bed Temperature');
    assert.equal(created.unit, '°C');
    for (const forbidden of [
      'id',
      'localKey',
      'template_version_id',
      'is_active',
      'created_at',
      'updated_at',
      'extra_field',
    ]) {
      assert.equal(forbidden in created, false, `POST must exclude '${forbidden}'`);
    }
    for (const key of Object.keys(created)) {
      assert.ok(
        (ALLOWED_TEMPLATE_SENSOR_FIELDS as readonly string[]).includes(key),
        `Unexpected POST field: ${key}`
      );
    }
    assert.equal('ui_selected' in (created.register_mapping ?? {}), false);
  });

  it('3. preserves register scale 0.01 without truncation or default override', () => {
    const parsed = parseDecimalInput('0.01');
    assert.deepEqual(parsed, { empty: false, valid: true, value: 0.01 });
    assert.equal(formatNumericInputValue(0.01), '0.01');

    const patch = buildRegisterMappingPatchPayload({
      ...BASE_MAPPING,
      scale: parsed.value as number,
    });
    assert.equal(patch.register_mapping?.scale, 0.01);
    assert.deepEqual(validateRegisterMapping(patch.register_mapping!, 'MODBUS_TCP'), {});
  });

  it('4. preserves register scale 0.1 and 1 without truncation or default override', () => {
    for (const scaleStr of ['0.1', '1']) {
      const parsed = parseDecimalInput(scaleStr);
      assert.equal(parsed.valid, true);
      assert.equal(parsed.value, Number(scaleStr));
      const patch = buildRegisterMappingPatchPayload({
        ...BASE_MAPPING,
        scale: parsed.value as number,
      });
      assert.equal(patch.register_mapping?.scale, Number(scaleStr));
      assert.deepEqual(validateRegisterMapping(patch.register_mapping!, 'MODBUS_TCP'), {});
    }
  });

  it('5. preserves register addresses 0, 5, and 6', () => {
    for (const addr of [0, 5, 6]) {
      const parsed = parseIntegerInput(String(addr));
      assert.deepEqual(parsed, { empty: false, valid: true, value: addr });
      assert.equal(formatNumericInputValue(addr), String(addr));
      const mapping = buildModbusRegisterMappingPayload({
        ...BASE_MAPPING,
        register_address: parsed.value as number,
      });
      assert.equal(mapping?.register_address, addr);
      assert.deepEqual(validateRegisterMapping(mapping!, 'MODBUS_TCP'), {});
    }
  });

  it('6. preserves explicit zero offsets and zero calibration_offset', () => {
    const patch = buildTemplateSensorUpdatePayload({
      calibration_offset: 0,
      display_order: 0,
      min_value: 0,
      max_value: 0,
      register_mapping: {
        ...BASE_MAPPING,
        register_address: 0,
        register_offset: 0,
        offset: 0,
      },
    });
    assert.equal(patch.calibration_offset, 0);
    assert.equal(patch.display_order, 0);
    assert.equal(patch.min_value, 0);
    assert.equal(patch.max_value, 0);
    assert.equal(patch.register_mapping?.register_address, 0);
    assert.equal(patch.register_mapping?.register_offset, 0);
    assert.equal(patch.register_mapping?.offset, 0);
  });

  it('7. preserves explicit false values', () => {
    const patch = buildTemplateSensorUpdatePayload({ is_required: false });
    assert.deepEqual(patch, { is_required: false });

    const diff = buildTemplateSensorPatchDiff(
      { ...BASE_SENSOR, is_required: true },
      { ...BASE_SENSOR, is_required: false }
    );
    assert.deepEqual(diff, { is_required: false });
  });

  it('8. preserves supported explicit null values and omits undefined fields', () => {
    const patch = buildTemplateSensorUpdatePayload({
      unit: null,
      min_value: null,
      max_value: null,
      default_value: null,
      sampling_interval: null,
      register_mapping: null,
      name: undefined,
      calibration_scale: undefined,
    });
    assert.equal(patch.unit, null);
    assert.equal(patch.min_value, null);
    assert.equal(patch.max_value, null);
    assert.equal(patch.default_value, null);
    assert.equal(patch.sampling_interval, null);
    assert.equal(patch.register_mapping, null);
    assert.equal('name' in patch, false);
    assert.equal('calibration_scale' in patch, false);

    // Nested polling_interval_sec: null preserved, undefined omitted
    const rmNull = buildModbusRegisterMappingPayload({
      ...BASE_MAPPING,
      polling_interval_sec: null,
    });
    assert.equal('polling_interval_sec' in rmNull!, true);
    assert.equal(rmNull!.polling_interval_sec, null);

    const rmUndef = buildModbusRegisterMappingPayload({
      ...BASE_MAPPING,
      polling_interval_sec: undefined,
    });
    assert.equal('polling_interval_sec' in rmUndef!, false);
  });

  it('9. mapping-only edits send only register_mapping and preserve unrelated sensor fields', () => {
    const mappingPatch = buildRegisterMappingPatchPayload({
      ...BASE_MAPPING,
      register_address: 5,
      scale: 0.01,
      offset: 0,
    });
    assert.deepEqual(Object.keys(mappingPatch), ['register_mapping']);
    assert.equal(mappingPatch.register_mapping?.register_address, 5);
    assert.equal(mappingPatch.register_mapping?.scale, 0.01);
    assert.equal(mappingPatch.register_mapping?.offset, 0);

    // Conversely, editing sensor calibration_scale / unit leaves register_mapping untouched
    const sensorDiff = buildTemplateSensorPatchDiff(BASE_SENSOR, {
      ...BASE_SENSOR,
      unit: 'K',
      calibration_scale: 1.5,
    });
    assert.deepEqual(sensorDiff, {
      unit: 'K',
      calibration_scale: 1.5,
    });
    assert.equal('register_mapping' in sensorDiff, false);
    assert.equal(BASE_SENSOR.register_mapping?.scale, 0.01);
  });

  it('10. enforces read-only published template versions in Details page', () => {
    const detailsPath = resolve(import.meta.dirname, '../../../pages/DeviceTemplateDetailsPage.tsx');
    const source = readFileSync(detailsPath, 'utf8');
    assert.match(source, /const isEditableDraft = canManage && !isArchived && version\?\.status === 'DRAFT';/);
    assert.match(source, /readOnly=\{!isEditableDraft\}/);
    const readOnlyMatches = source.match(/readOnly=\{!isEditableDraft\}/g) ?? [];
    assert.ok(readOnlyMatches.length >= 2, 'Both sensor and register mapping editors must receive readOnly={!isEditableDraft}');
  });

  it('11. template creation wizard workflow uses allowlisted sensor payload builders', () => {
    const wizardPath = resolve(import.meta.dirname, '../components/TemplateWizard.tsx');
    const apiPath = resolve(import.meta.dirname, '../api/deviceTemplateApi.ts');
    const wizardSrc = readFileSync(wizardPath, 'utf8');
    const apiSrc = readFileSync(apiPath, 'utf8');

    assert.match(wizardSrc, /buildTemplateSensorCreatePayload/);
    assert.match(wizardSrc, /buildTemplateSensorUpdatePayload/);
    assert.match(apiSrc, /buildTemplateSensorCreatePayload\(payload\)/);
    assert.match(apiSrc, /buildTemplateSensorUpdatePayload\(payload\)/);
  });

  it('12. formats FastAPI/Pydantic validation errors with field paths, msg, and type without exposing secrets', () => {
    const formatted = formatValidationErrorDetails([
      {
        type: 'extra_forbidden',
        loc: ['body', 'id'],
        msg: 'Extra inputs are not permitted',
        input: 'secret-token-value',
      },
      {
        type: 'value_error',
        loc: ['body', 'register_mapping', 'scale'],
        msg: 'Invalid value',
        input: 0,
      },
    ]);
    assert.equal(
      formatted,
      'id: Extra inputs are not permitted (extra_forbidden); register_mapping.scale: Invalid value (value_error)'
    );
    assert.equal(formatted?.includes('secret-token-value'), false);

    const extracted = extractResponseErrorDetail({
      detail: [
        {
          loc: ['body', 'register_mapping', 'scale'],
          msg: 'Invalid value',
          type: 'float_parsing',
        },
      ],
    });
    assert.equal(extracted, 'register_mapping.scale: Invalid value (float_parsing)');
    assert.equal(extractResponseErrorDetail({ detail: 'Direct backend error' }), 'Direct backend error');
  });
});
