import { useState, type FC } from 'react';
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControl,
  Grid,
  IconButton,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material';
import {
  Clear as ClearIcon,
  EditOutlined as EditIcon,
} from '@mui/icons-material';
import type {
  ConnectivityProtocol,
  ModbusDataType,
  ModbusFunctionCode,
  ModbusOrder,
  ModbusRegisterMapping,
  TemplateSensorUpdatePayload,
} from '../types';
import { isIndustrialProtocol, isModbusProtocol } from '../utils/templateFormatting';
import {
  buildRegisterMappingPatchPayload,
  formatNumericInputValue,
  parseDecimalInput,
  parseIntegerInput,
} from '../utils/templateSensorPayload';
import {
  REGISTER_COUNT_BY_TYPE,
  validateRegisterMapping,
} from '../utils/templateValidation';
import type { EditableTemplateSensor } from './TemplateSensorEditor';
import { RegisterAllocationView } from './RegisterAllocationView';

interface RegisterMappingEditorProps {
  protocol: ConnectivityProtocol;
  sensors: EditableTemplateSensor[];
  readOnly?: boolean;
  onUpdateSensor: (
    target: EditableTemplateSensor,
    payload: TemplateSensorUpdatePayload
  ) => Promise<void> | void;
  busy?: boolean;
}

interface RegisterMappingNumericDraft {
  unit_id: string;
  register_address: string;
  register_offset: string;
  register_count: string;
  scale: string;
  offset: string;
  polling_interval_sec: string;
}

const buildNumericDraft = (mapping: ModbusRegisterMapping): RegisterMappingNumericDraft => ({
  unit_id: formatNumericInputValue(mapping.unit_id),
  register_address: formatNumericInputValue(mapping.register_address),
  register_offset: formatNumericInputValue(mapping.register_offset),
  register_count: formatNumericInputValue(mapping.register_count),
  scale: formatNumericInputValue(mapping.scale),
  offset: formatNumericInputValue(mapping.offset),
  polling_interval_sec: formatNumericInputValue(mapping.polling_interval_sec),
});

export const RegisterMappingEditor: FC<RegisterMappingEditorProps> = ({
  protocol,
  sensors,
  readOnly = false,
  onUpdateSensor,
  busy = false,
}) => {
  const [editing, setEditing] = useState<EditableTemplateSensor | null>(null);
  const [form, setForm] = useState<ModbusRegisterMapping | null>(null);
  const [numericDraft, setNumericDraft] = useState<RegisterMappingNumericDraft | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [tableError, setTableError] = useState<string | null>(null);

  if (!isIndustrialProtocol(protocol)) {
    return (
      <Alert severity="info">
        Register mapping is only applicable to industrial protocols (MODBUS_TCP, MODBUS_RTU,
        OPC_UA). The selected protocol <strong>{protocol}</strong> does not use Modbus registers.
      </Alert>
    );
  }

  const openEditor = (sensor: EditableTemplateSensor) => {
    const initialMapping: ModbusRegisterMapping = sensor.register_mapping
      ? {
          protocol: sensor.register_mapping.protocol,
          unit_id: sensor.register_mapping.unit_id,
          function_code: sensor.register_mapping.function_code,
          register_address: sensor.register_mapping.register_address,
          register_offset: sensor.register_mapping.register_offset,
          register_count: sensor.register_mapping.register_count,
          data_type: sensor.register_mapping.data_type,
          word_order: sensor.register_mapping.word_order,
          byte_order: sensor.register_mapping.byte_order,
          scale: sensor.register_mapping.scale,
          offset: sensor.register_mapping.offset,
          ...(sensor.register_mapping.polling_interval_sec !== undefined
            ? { polling_interval_sec: sensor.register_mapping.polling_interval_sec }
            : {}),
        }
      : {
          protocol: protocol as 'MODBUS_TCP' | 'MODBUS_RTU' | 'OPC_UA',
          unit_id: 1,
          function_code: 3,
          register_address: 0,
          register_offset: 0,
          register_count: 1,
          data_type: 'uint16',
          word_order: 'big',
          byte_order: 'big',
          scale: 1,
          offset: 0,
          polling_interval_sec: sensor.sampling_interval ?? 5,
        };
    setEditing(sensor);
    setForm(initialMapping);
    setNumericDraft(buildNumericDraft(initialMapping));
    setErrors({});
    setSubmitError(null);
    setTableError(null);
  };

  const handleSave = async () => {
    if (!editing || !form || !numericDraft) return;
    const parseErrs: Record<string, string> = {};

    const unitId = parseIntegerInput(numericDraft.unit_id);
    if (unitId.empty || !unitId.valid || unitId.value === null) {
      parseErrs.unit_id = 'Unit ID must be an integer between 1 and 247.';
    }
    const regAddr = parseIntegerInput(numericDraft.register_address);
    if (regAddr.empty || !regAddr.valid || regAddr.value === null) {
      parseErrs.register_address = 'Register address must be an integer between 0 and 65535.';
    }
    const regOffset = parseIntegerInput(numericDraft.register_offset);
    if (regOffset.empty || !regOffset.valid || regOffset.value === null) {
      parseErrs.register_offset = 'Register offset must be an integer between 0 and 65535.';
    }
    const regCount = parseIntegerInput(numericDraft.register_count);
    if (regCount.empty || !regCount.valid || regCount.value === null) {
      parseErrs.register_count = 'Register count must be a positive integer.';
    }
    const scale = parseDecimalInput(numericDraft.scale);
    if (scale.empty || !scale.valid || scale.value === null) {
      parseErrs.scale = 'Register scale must be a finite non-zero number.';
    }
    const offset = parseDecimalInput(numericDraft.offset);
    if (offset.empty || !offset.valid || offset.value === null) {
      parseErrs.offset = 'Register offset must be a finite number.';
    }
    const pollOverride = parseIntegerInput(numericDraft.polling_interval_sec);
    if (!pollOverride.valid) {
      parseErrs.polling_interval_sec = 'Polling interval must be an integer between 1 and 86,400 seconds.';
    }

    if (Object.keys(parseErrs).length > 0) {
      setErrors(parseErrs);
      return;
    }

    const nextMapping: ModbusRegisterMapping = {
      protocol: form.protocol,
      unit_id: unitId.value as number,
      function_code: form.function_code,
      register_address: regAddr.value as number,
      register_offset: regOffset.value as number,
      register_count: regCount.value as number,
      data_type: form.data_type,
      word_order: form.word_order,
      byte_order: form.byte_order,
      scale: scale.value as number,
      offset: offset.value as number,
      polling_interval_sec: pollOverride.empty ? null : pollOverride.value,
    };

    const errs = validateRegisterMapping(nextMapping, protocol);
    if (Object.keys(errs).length > 0) {
      setErrors(errs);
      return;
    }
    setErrors({});
    setSubmitError(null);
    try {
      await onUpdateSensor(editing, buildRegisterMappingPatchPayload(nextMapping));
      setEditing(null);
      setForm(null);
      setNumericDraft(null);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Failed to save register mapping.');
    }
  };

  const handleClear = async (sensor: EditableTemplateSensor) => {
    setTableError(null);
    try {
      await onUpdateSensor(sensor, buildRegisterMappingPatchPayload(null));
    } catch (err) {
      setTableError(err instanceof Error ? err.message : 'Failed to clear register mapping.');
    }
  };

  const closeDialog = () => {
    setEditing(null);
    setForm(null);
    setNumericDraft(null);
  };

  return (
    <Stack spacing={3}>
      <Box>
        <Typography variant="h6" sx={{ fontWeight: 700, mb: 0.5 }}>
          Modbus Register Mapping &amp; Allocation
        </Typography>
        <Typography variant="body2" color="text.secondary">
          Configure register addresses, encoding types, byte/word order, and scaling. The relative{' '}
          <code>unit_id</code> is preserved for schema compatibility; actual equipment IP addresses
          and deployment-specific slave IDs remain separate on each device.
        </Typography>
      </Box>

      {tableError && (
        <Alert severity="error" onClose={() => setTableError(null)}>
          {tableError}
        </Alert>
      )}

      {sensors.length === 0 ? (
        <Alert severity="info">Add sensors in Step 4 before assigning register mappings.</Alert>
      ) : (
        <Grid container spacing={2.5}>
          <Grid size={{ xs: 12, lg: 7 }}>
            <TableContainer component={Paper} variant="outlined">
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ fontWeight: 700 }}>Sensor</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>FC / Unit</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Address</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Count</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Type</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Scale</TableCell>
                    {!readOnly && (
                      <TableCell align="right" sx={{ fontWeight: 700 }}>
                        Actions
                      </TableCell>
                    )}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {sensors.map((s) => {
                    const rm = s.register_mapping;
                    return (
                      <TableRow key={s.localKey} hover>
                        <TableCell>
                          <Typography variant="body2" sx={{ fontWeight: 600 }}>
                            {s.code}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {s.name}
                          </Typography>
                        </TableCell>
                        <TableCell>{rm ? `FC${rm.function_code} / U${rm.unit_id}` : '—'}</TableCell>
                        <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace' }}>
                          {rm ? `${rm.register_address}${rm.register_offset ? `+${rm.register_offset}` : ''}` : 'Unmapped'}
                        </TableCell>
                        <TableCell>{rm ? rm.register_count : '—'}</TableCell>
                        <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace' }}>
                          {rm ? rm.data_type.toUpperCase() : '—'}
                        </TableCell>
                        <TableCell>{rm ? rm.scale : '—'}</TableCell>
                        {!readOnly && (
                          <TableCell align="right">
                            <Stack direction="row" spacing={0.5} sx={{ justifyContent: 'flex-end' }}>
                              <Tooltip title={rm ? 'Edit mapping' : 'Map register'}>
                                <IconButton size="small" onClick={() => openEditor(s)} disabled={busy}>
                                  <EditIcon fontSize="small" />
                                </IconButton>
                              </Tooltip>
                              {rm && (
                                <Tooltip title="Clear mapping">
                                  <IconButton
                                    size="small"
                                    color="error"
                                    onClick={() => handleClear(s)}
                                    disabled={busy}
                                  >
                                    <ClearIcon fontSize="small" />
                                  </IconButton>
                                </Tooltip>
                              )}
                            </Stack>
                          </TableCell>
                        )}
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </TableContainer>
          </Grid>

          <Grid size={{ xs: 12, lg: 5 }}>
            <RegisterAllocationView sensors={sensors} />
          </Grid>
        </Grid>
      )}

      <Dialog open={Boolean(editing && form && numericDraft)} onClose={closeDialog} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>
          Register Mapping — {editing?.code}
        </DialogTitle>
        <DialogContent>
          {form && numericDraft && (
            <Grid container spacing={2} sx={{ pt: 1 }}>
              {(submitError || errors.register_mapping) && (
                <Grid size={{ xs: 12 }}>
                  <Alert severity="error">{submitError || errors.register_mapping}</Alert>
                </Grid>
              )}
              <Grid size={{ xs: 6 }}>
                <FormControl fullWidth size="small" error={Boolean(errors.function_code)}>
                  <InputLabel>Function Code</InputLabel>
                  <Select
                    label="Function Code"
                    value={form.function_code}
                    onChange={(e) => {
                      const nextFc = Number(e.target.value) as ModbusFunctionCode;
                      const nextDt: ModbusDataType =
                        isModbusProtocol(protocol) && (nextFc === 1 || nextFc === 2)
                          ? 'bool'
                          : form.data_type === 'bool' && (nextFc === 3 || nextFc === 4)
                          ? 'uint16'
                          : form.data_type;
                      const nextCount = REGISTER_COUNT_BY_TYPE[nextDt];
                      setForm({
                        ...form,
                        function_code: nextFc,
                        data_type: nextDt,
                        register_count: nextCount,
                      });
                      setNumericDraft({
                        ...numericDraft,
                        register_count: String(nextCount),
                      });
                    }}
                  >
                    <MenuItem value={1}>FC 1 (Coils)</MenuItem>
                    <MenuItem value={2}>FC 2 (Discrete Inputs)</MenuItem>
                    <MenuItem value={3}>FC 3 (Holding Registers)</MenuItem>
                    <MenuItem value={4}>FC 4 (Input Registers)</MenuItem>
                  </Select>
                </FormControl>
              </Grid>
              <Grid size={{ xs: 6 }}>
                <TextField
                  fullWidth size="small" type="number" label="Relative Unit ID"
                  value={numericDraft.unit_id}
                  onChange={(e) => setNumericDraft({ ...numericDraft, unit_id: e.target.value })}
                  error={Boolean(errors.unit_id)}
                  helperText={errors.unit_id || 'Schema default (1–247)'}
                  slotProps={{ htmlInput: { min: 1, max: 247, step: 1 } }}
                />
              </Grid>
              <Grid size={{ xs: 4 }}>
                <TextField
                  fullWidth size="small" type="number" label="Register Address"
                  value={numericDraft.register_address}
                  onChange={(e) =>
                    setNumericDraft({ ...numericDraft, register_address: e.target.value })
                  }
                  error={Boolean(errors.register_address)} helperText={errors.register_address}
                  slotProps={{ htmlInput: { min: 0, max: 65535, step: 1 } }}
                />
              </Grid>
              <Grid size={{ xs: 4 }}>
                <TextField
                  fullWidth size="small" type="number" label="Register Offset"
                  value={numericDraft.register_offset}
                  onChange={(e) =>
                    setNumericDraft({ ...numericDraft, register_offset: e.target.value })
                  }
                  error={Boolean(errors.register_offset)} helperText={errors.register_offset}
                  slotProps={{ htmlInput: { min: 0, max: 65535, step: 1 } }}
                />
              </Grid>
              <Grid size={{ xs: 4 }}>
                <TextField
                  fullWidth size="small" type="number" label="Register Count"
                  value={numericDraft.register_count}
                  onChange={(e) =>
                    setNumericDraft({ ...numericDraft, register_count: e.target.value })
                  }
                  error={Boolean(errors.register_count)} helperText={errors.register_count}
                  slotProps={{ htmlInput: { min: 1, max: 125, step: 1 } }}
                />
              </Grid>
              <Grid size={{ xs: 4 }}>
                <FormControl fullWidth size="small" error={Boolean(errors.data_type)}>
                  <InputLabel>Register Type</InputLabel>
                  <Select
                    label="Register Type"
                    value={form.data_type}
                    onChange={(e) => {
                      const nextDt = e.target.value as ModbusDataType;
                      const nextCount = REGISTER_COUNT_BY_TYPE[nextDt];
                      setForm({
                        ...form,
                        data_type: nextDt,
                        register_count: nextCount,
                      });
                      setNumericDraft({
                        ...numericDraft,
                        register_count: String(nextCount),
                      });
                    }}
                  >
                    <MenuItem value="uint16">UINT16 (1)</MenuItem>
                    <MenuItem value="int16">INT16 (1)</MenuItem>
                    <MenuItem value="uint32">UINT32 (2)</MenuItem>
                    <MenuItem value="int32">INT32 (2)</MenuItem>
                    <MenuItem value="float32">FLOAT32 (2)</MenuItem>
                    <MenuItem value="bool">BOOL (1)</MenuItem>
                  </Select>
                  {errors.data_type && (
                    <Typography variant="caption" color="error">{errors.data_type}</Typography>
                  )}
                </FormControl>
              </Grid>
              <Grid size={{ xs: 4 }}>
                <FormControl fullWidth size="small">
                  <InputLabel>Word Order</InputLabel>
                  <Select label="Word Order" value={form.word_order} onChange={(e) => setForm({ ...form, word_order: e.target.value as ModbusOrder })}>
                    <MenuItem value="big">Big</MenuItem>
                    <MenuItem value="little">Little</MenuItem>
                  </Select>
                </FormControl>
              </Grid>
              <Grid size={{ xs: 4 }}>
                <FormControl fullWidth size="small">
                  <InputLabel>Byte Order</InputLabel>
                  <Select label="Byte Order" value={form.byte_order} onChange={(e) => setForm({ ...form, byte_order: e.target.value as ModbusOrder })}>
                    <MenuItem value="big">Big</MenuItem>
                    <MenuItem value="little">Little</MenuItem>
                  </Select>
                </FormControl>
              </Grid>
              <Grid size={{ xs: 4 }}>
                <TextField
                  fullWidth size="small" type="number" label="Scale"
                  value={numericDraft.scale}
                  onChange={(e) => setNumericDraft({ ...numericDraft, scale: e.target.value })}
                  error={Boolean(errors.scale)} helperText={errors.scale}
                  slotProps={{ htmlInput: { step: 'any' } }}
                />
              </Grid>
              <Grid size={{ xs: 4 }}>
                <TextField
                  fullWidth size="small" type="number" label="Offset"
                  value={numericDraft.offset}
                  onChange={(e) => setNumericDraft({ ...numericDraft, offset: e.target.value })}
                  error={Boolean(errors.offset)} helperText={errors.offset}
                  slotProps={{ htmlInput: { step: 'any' } }}
                />
              </Grid>
              <Grid size={{ xs: 4 }}>
                <TextField
                  fullWidth size="small" type="number" label="Poll Override (s)"
                  value={numericDraft.polling_interval_sec}
                  onChange={(e) =>
                    setNumericDraft({
                      ...numericDraft,
                      polling_interval_sec: e.target.value,
                    })
                  }
                  error={Boolean(errors.polling_interval_sec)}
                  helperText={errors.polling_interval_sec}
                  slotProps={{ htmlInput: { min: 1, max: 86400, step: 1 } }}
                />
              </Grid>
            </Grid>
          )}
        </DialogContent>
        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button color="inherit" onClick={closeDialog}>Cancel</Button>
          <Button variant="contained" onClick={handleSave} disabled={busy}>
            Save Mapping
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
};
