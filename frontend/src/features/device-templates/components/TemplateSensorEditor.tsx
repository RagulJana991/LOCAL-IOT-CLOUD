import { useState, type FC } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControl,
  FormControlLabel,
  Grid,
  IconButton,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  Stack,
  Switch,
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
  Add as AddIcon,
  ContentCopy as DuplicateIcon,
  DeleteOutlined as DeleteIcon,
  EditOutlined as EditIcon,
} from '@mui/icons-material';
import type {
  ConnectivityProtocol,
  SensorDataType,
  TemplateSensorCreatePayload,
  TemplateSensorUpdatePayload,
} from '../types';
import {
  SENSOR_DATA_TYPE_OPTIONS,
  SENSOR_TYPE_SUGGESTIONS,
} from '../utils/templateFormatting';
import {
  buildTemplateSensorCreatePayload,
  buildTemplateSensorPatchDiff,
  formatNumericInputValue,
  parseDecimalInput,
  parseIntegerInput,
} from '../utils/templateSensorPayload';
import { validateSensorDraft } from '../utils/templateValidation';

export interface EditableTemplateSensor extends TemplateSensorCreatePayload {
  id?: string;
  localKey: string;
}

interface TemplateSensorEditorProps {
  protocol: ConnectivityProtocol;
  sensors: EditableTemplateSensor[];
  readOnly?: boolean;
  onAdd: (sensor: TemplateSensorCreatePayload) => Promise<void> | void;
  onUpdate: (
    target: EditableTemplateSensor,
    payload: TemplateSensorUpdatePayload
  ) => Promise<void> | void;
  onRemove: (target: EditableTemplateSensor) => Promise<void> | void;
  busy?: boolean;
}

interface SensorNumericDraft {
  min_value: string;
  max_value: string;
  sampling_interval: string;
  calibration_scale: string;
  calibration_offset: string;
  display_order: string;
}

const EMPTY_FORM: TemplateSensorCreatePayload = {
  code: '',
  name: '',
  sensor_type: 'CUSTOM',
  unit: '',
  data_type: 'number',
  min_value: null,
  max_value: null,
  default_value: null,
  sampling_interval: 5,
  calibration_scale: 1,
  calibration_offset: 0,
  is_required: true,
  display_order: 0,
};

const buildSensorNumericDraft = (sensor: TemplateSensorCreatePayload): SensorNumericDraft => ({
  min_value: formatNumericInputValue(sensor.min_value),
  max_value: formatNumericInputValue(sensor.max_value),
  sampling_interval: formatNumericInputValue(sensor.sampling_interval),
  calibration_scale: formatNumericInputValue(sensor.calibration_scale ?? 1),
  calibration_offset: formatNumericInputValue(sensor.calibration_offset ?? 0),
  display_order: formatNumericInputValue(sensor.display_order ?? 0),
});

export const TemplateSensorEditor: FC<TemplateSensorEditorProps> = ({
  protocol,
  sensors,
  readOnly = false,
  onAdd,
  onUpdate,
  onRemove,
  busy = false,
}) => {
  const [dialogOpen, setDialogOpen] = useState(false);
  const [editing, setEditing] = useState<EditableTemplateSensor | null>(null);
  const [form, setForm] = useState<TemplateSensorCreatePayload>(EMPTY_FORM);
  const [numericDraft, setNumericDraft] = useState<SensorNumericDraft>(() =>
    buildSensorNumericDraft(EMPTY_FORM)
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);

  const openCreate = () => {
    const nextForm: TemplateSensorCreatePayload = {
      ...EMPTY_FORM,
      display_order: sensors.length,
    };
    setEditing(null);
    setForm(nextForm);
    setNumericDraft(buildSensorNumericDraft(nextForm));
    setErrors({});
    setSubmitError(null);
    setDialogOpen(true);
  };

  const openEdit = (sensor: EditableTemplateSensor) => {
    const nextForm: TemplateSensorCreatePayload = {
      code: sensor.code,
      name: sensor.name,
      sensor_type: sensor.sensor_type ?? 'CUSTOM',
      unit: sensor.unit ?? '',
      data_type: sensor.data_type ?? 'number',
      min_value: sensor.min_value ?? null,
      max_value: sensor.max_value ?? null,
      default_value: sensor.default_value ?? null,
      sampling_interval: sensor.sampling_interval === undefined ? 5 : sensor.sampling_interval,
      calibration_scale: sensor.calibration_scale ?? 1,
      calibration_offset: sensor.calibration_offset ?? 0,
      register_mapping: sensor.register_mapping,
      is_required: sensor.is_required ?? true,
      display_order: sensor.display_order ?? 0,
    };
    setEditing(sensor);
    setForm(nextForm);
    setNumericDraft(buildSensorNumericDraft(nextForm));
    setErrors({});
    setSubmitError(null);
    setDialogOpen(true);
  };

  const openDuplicate = (sensor: EditableTemplateSensor) => {
    const nextForm: TemplateSensorCreatePayload = {
      code: `${sensor.code.slice(0, 17)}_2`,
      name: `${sensor.name} (Copy)`,
      sensor_type: sensor.sensor_type ?? 'CUSTOM',
      unit: sensor.unit ?? '',
      data_type: sensor.data_type ?? 'number',
      min_value: sensor.min_value ?? null,
      max_value: sensor.max_value ?? null,
      default_value: sensor.default_value ?? null,
      sampling_interval: sensor.sampling_interval ?? 5,
      calibration_scale: sensor.calibration_scale ?? 1,
      calibration_offset: sensor.calibration_offset ?? 0,
      register_mapping: null, // avoid copying colliding register address
      is_required: sensor.is_required ?? true,
      display_order: sensors.length,
    };
    setEditing(null);
    setForm(nextForm);
    setNumericDraft(buildSensorNumericDraft(nextForm));
    setErrors({});
    setSubmitError(null);
    setDialogOpen(true);
  };

  const handleSave = async () => {
    const parseErrs: Record<string, string> = {};
    const dataType: SensorDataType = form.data_type ?? 'number';

    const minVal =
      dataType === 'number' ? parseDecimalInput(numericDraft.min_value) : { empty: true, valid: true, value: null };
    if (!minVal.valid) {
      parseErrs.min_value = 'Minimum value must be a valid number.';
    }
    const maxVal =
      dataType === 'number' ? parseDecimalInput(numericDraft.max_value) : { empty: true, valid: true, value: null };
    if (!maxVal.valid) {
      parseErrs.max_value = 'Maximum value must be a valid number.';
    }
    const samplingInterval = parseIntegerInput(numericDraft.sampling_interval);
    if (!samplingInterval.valid) {
      parseErrs.sampling_interval = 'Sampling interval must be an integer between 1 and 86,400 seconds.';
    }
    const calibrationScale = parseDecimalInput(numericDraft.calibration_scale);
    if (calibrationScale.empty || !calibrationScale.valid || calibrationScale.value === null) {
      parseErrs.calibration_scale = 'Calibration scale must be finite and non-zero.';
    }
    const calibrationOffset = parseDecimalInput(numericDraft.calibration_offset);
    if (calibrationOffset.empty || !calibrationOffset.valid || calibrationOffset.value === null) {
      parseErrs.calibration_offset = 'Calibration offset must be a finite number.';
    }
    const displayOrder = parseIntegerInput(numericDraft.display_order);
    if (displayOrder.empty || !displayOrder.valid || displayOrder.value === null) {
      parseErrs.display_order = 'Display order must be a non-negative integer.';
    }

    if (Object.keys(parseErrs).length > 0) {
      setErrors(parseErrs);
      return;
    }

    const cleaned = buildTemplateSensorCreatePayload({
      code: form.code,
      name: form.name,
      sensor_type: form.sensor_type || 'CUSTOM',
      unit: form.unit ?? null,
      data_type: dataType,
      min_value: minVal.empty ? null : minVal.value,
      max_value: maxVal.empty ? null : maxVal.value,
      default_value: form.default_value ?? null,
      sampling_interval: samplingInterval.empty ? null : samplingInterval.value,
      calibration_scale: calibrationScale.value as number,
      calibration_offset: calibrationOffset.value as number,
      register_mapping: form.register_mapping ?? null,
      is_required: form.is_required ?? true,
      display_order: displayOrder.value as number,
    });
    const fieldErrs = validateSensorDraft(cleaned, protocol);
    const duplicate = sensors.some(
      (s) => s.code.toUpperCase() === cleaned.code && s.localKey !== editing?.localKey
    );
    if (duplicate) {
      fieldErrs.code = `Sensor code '${cleaned.code}' is already defined in this version.`;
    }
    if (Object.keys(fieldErrs).length > 0) {
      setErrors(fieldErrs);
      return;
    }
    setErrors({});
    setSubmitError(null);
    try {
      if (editing) {
        const patch = buildTemplateSensorPatchDiff(editing, cleaned);
        if (Object.keys(patch).length > 0) {
          await onUpdate(editing, patch);
        }
      } else {
        await onAdd(cleaned);
      }
      setDialogOpen(false);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Failed to save sensor.');
    }
  };

  return (
    <Box>
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 2, flexWrap: 'wrap', gap: 1 }}>
        <Box>
          <Typography variant="h6" sx={{ fontWeight: 700 }}>
            Sensor Definitions ({sensors.length})
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Define reusable telemetry metrics. Measurement data types (number, boolean, string, json,
            geo) are configured independently from Modbus register encoding types.
          </Typography>
        </Box>
        {!readOnly && (
          <Button variant="contained" startIcon={<AddIcon />} onClick={openCreate} disabled={busy}>
            Add Sensor
          </Button>
        )}
      </Stack>

      {sensors.length === 0 ? (
        <Paper variant="outlined" sx={{ p: 4, textAlign: 'center' }}>
          <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 0.5 }}>
            No sensors defined yet
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Add sensors such as temperature, power consumption, or progress to describe the
            equipment&apos;s reusable telemetry profile.
          </Typography>
          {!readOnly && (
            <Button variant="outlined" startIcon={<AddIcon />} onClick={openCreate}>
              Add First Sensor
            </Button>
          )}
        </Paper>
      ) : (
        <TableContainer component={Paper} variant="outlined">
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 700 }}>Order</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Sensor</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Type</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Data Type</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Bounds / Default</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Calibration</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Interval</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Required</TableCell>
                {!readOnly && (
                  <TableCell align="right" sx={{ fontWeight: 700 }}>
                    Actions
                  </TableCell>
                )}
              </TableRow>
            </TableHead>
            <TableBody>
              {[...sensors]
                .sort((a, b) => (a.display_order ?? 0) - (b.display_order ?? 0) || a.code.localeCompare(b.code))
                .map((s) => (
                  <TableRow key={s.localKey} hover>
                    <TableCell>{s.display_order ?? 0}</TableCell>
                    <TableCell>
                      <Typography variant="body2" sx={{ fontWeight: 600 }}>
                        {s.name}
                      </Typography>
                      <Typography variant="caption" sx={{ fontFamily: '"IBM Plex Mono", monospace', color: 'text.secondary' }}>
                        {s.code} {s.unit ? `· ${s.unit}` : ''}
                      </Typography>
                    </TableCell>
                    <TableCell>
                      <Chip size="small" label={s.sensor_type || 'CUSTOM'} variant="outlined" />
                    </TableCell>
                    <TableCell>{s.data_type || 'number'}</TableCell>
                    <TableCell>
                      <Typography variant="caption">
                        {s.min_value ?? '—'} .. {s.max_value ?? '—'}
                        {s.default_value ? ` (def: ${s.default_value})` : ''}
                      </Typography>
                    </TableCell>
                    <TableCell>
                      <Typography variant="caption" sx={{ fontFamily: '"IBM Plex Mono", monospace' }}>
                        ×{s.calibration_scale ?? 1} + {s.calibration_offset ?? 0}
                      </Typography>
                    </TableCell>
                    <TableCell>{s.sampling_interval ?? 5}s</TableCell>
                    <TableCell>{s.is_required !== false ? 'Yes' : 'Optional'}</TableCell>
                    {!readOnly && (
                      <TableCell align="right">
                        <Stack direction="row" spacing={0.5} sx={{ justifyContent: 'flex-end' }}>
                          <Tooltip title="Edit sensor">
                            <IconButton size="small" onClick={() => openEdit(s)} disabled={busy}>
                              <EditIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>
                          <Tooltip title="Duplicate sensor">
                            <IconButton size="small" onClick={() => openDuplicate(s)} disabled={busy}>
                              <DuplicateIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>
                          <Tooltip title="Remove sensor">
                            <IconButton size="small" color="error" onClick={() => onRemove(s)} disabled={busy}>
                              <DeleteIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>
                        </Stack>
                      </TableCell>
                    )}
                  </TableRow>
                ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} maxWidth="md" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>
          {editing ? `Edit Sensor — ${editing.code}` : 'Add Sensor Definition'}
        </DialogTitle>
        <DialogContent>
          <Grid container spacing={2} sx={{ pt: 1 }}>
            {submitError && (
              <Grid size={{ xs: 12 }}>
                <Alert severity="error">{submitError}</Alert>
              </Grid>
            )}
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField
                fullWidth required size="small" label="Sensor Name"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                error={Boolean(errors.name)} helperText={errors.name}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField
                fullWidth required size="small" label="Sensor Code"
                value={form.code}
                onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })}
                error={Boolean(errors.code)}
                helperText={errors.code || '2–20 chars, unique per version.'}
                slotProps={{ input: { sx: { fontFamily: '"IBM Plex Mono", monospace' } } }}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <FormControl fullWidth size="small">
                <InputLabel>Sensor Type</InputLabel>
                <Select
                  label="Sensor Type"
                  value={SENSOR_TYPE_SUGGESTIONS.includes(form.sensor_type || 'CUSTOM') ? form.sensor_type : 'CUSTOM'}
                  onChange={(e) => setForm({ ...form, sensor_type: e.target.value })}
                >
                  {SENSOR_TYPE_SUGGESTIONS.map((t) => (
                    <MenuItem key={t} value={t}>{t}</MenuItem>
                  ))}
                </Select>
              </FormControl>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                fullWidth size="small" label="Measurement Unit"
                placeholder="e.g., °C, W, %"
                value={form.unit ?? ''}
                onChange={(e) => setForm({ ...form, unit: e.target.value })}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <FormControl fullWidth size="small">
                <InputLabel>Telemetry Data Type</InputLabel>
                <Select
                  label="Telemetry Data Type"
                  value={form.data_type ?? 'number'}
                  onChange={(e) => {
                    const nextDt = e.target.value as SensorDataType;
                    setForm({
                      ...form,
                      data_type: nextDt,
                      min_value: nextDt === 'number' ? form.min_value : null,
                      max_value: nextDt === 'number' ? form.max_value : null,
                    });
                  }}
                >
                  {SENSOR_DATA_TYPE_OPTIONS.map((opt) => (
                    <MenuItem key={opt.value} value={opt.value}>{opt.label}</MenuItem>
                  ))}
                </Select>
              </FormControl>
            </Grid>

            {(form.data_type ?? 'number') === 'number' && (
              <>
                <Grid size={{ xs: 12, sm: 4 }}>
                  <TextField
                    fullWidth size="small" type="number" label="Minimum Value"
                    value={numericDraft.min_value}
                    onChange={(e) => setNumericDraft({ ...numericDraft, min_value: e.target.value })}
                    error={Boolean(errors.min_value)} helperText={errors.min_value}
                    slotProps={{ htmlInput: { step: 'any' } }}
                  />
                </Grid>
                <Grid size={{ xs: 12, sm: 4 }}>
                  <TextField
                    fullWidth size="small" type="number" label="Maximum Value"
                    value={numericDraft.max_value}
                    onChange={(e) => setNumericDraft({ ...numericDraft, max_value: e.target.value })}
                    error={Boolean(errors.max_value)} helperText={errors.max_value}
                    slotProps={{ htmlInput: { step: 'any' } }}
                  />
                </Grid>
              </>
            )}

            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                fullWidth size="small" label="Default Value (optional)"
                value={form.default_value ?? ''}
                onChange={(e) => setForm({ ...form, default_value: e.target.value })}
                error={Boolean(errors.default_value)} helperText={errors.default_value}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                fullWidth size="small" type="number" label="Sampling Interval (s)"
                value={numericDraft.sampling_interval}
                onChange={(e) => setNumericDraft({ ...numericDraft, sampling_interval: e.target.value })}
                error={Boolean(errors.sampling_interval)} helperText={errors.sampling_interval}
                slotProps={{ htmlInput: { min: 1, max: 86400, step: 1 } }}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                fullWidth size="small" type="number" label="Calibration Scale"
                value={numericDraft.calibration_scale}
                onChange={(e) => setNumericDraft({ ...numericDraft, calibration_scale: e.target.value })}
                error={Boolean(errors.calibration_scale)} helperText={errors.calibration_scale}
                slotProps={{ htmlInput: { step: 'any' } }}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                fullWidth size="small" type="number" label="Calibration Offset"
                value={numericDraft.calibration_offset}
                onChange={(e) => setNumericDraft({ ...numericDraft, calibration_offset: e.target.value })}
                error={Boolean(errors.calibration_offset)} helperText={errors.calibration_offset}
                slotProps={{ htmlInput: { step: 'any' } }}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 3 }}>
              <TextField
                fullWidth size="small" type="number" label="Display Order"
                value={numericDraft.display_order}
                onChange={(e) => setNumericDraft({ ...numericDraft, display_order: e.target.value })}
                error={Boolean(errors.display_order)} helperText={errors.display_order}
                slotProps={{ htmlInput: { min: 0, step: 1 } }}
              />
            </Grid>
            <Grid size={{ xs: 12 }}>
              <FormControlLabel
                control={
                  <Switch
                    checked={form.is_required ?? true}
                    onChange={(e) => setForm({ ...form, is_required: e.target.checked })}
                  />
                }
                label="Required sensor when instantiating devices from this template"
              />
            </Grid>
          </Grid>
        </DialogContent>
        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button color="inherit" onClick={() => setDialogOpen(false)}>
            Cancel
          </Button>
          <Button variant="contained" onClick={handleSave} disabled={busy}>
            {editing ? 'Update Sensor' : 'Add Sensor'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
};
