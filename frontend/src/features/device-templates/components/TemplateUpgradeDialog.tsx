import { useEffect, useState, type FC } from 'react';
import { useSnackbar } from 'notistack';
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControl,
  FormControlLabel,
  Grid,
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
  Typography,
} from '@mui/material';
import { alpha, useTheme, type Theme } from '@mui/material/styles';
import {
  useApplyTemplateUpgradeMutation,
  usePreviewTemplateUpgradeMutation,
} from '../hooks/useTemplateAssignments';
import type {
  AvailableTemplateVersion,
  TemplateUpgradePreviewResponse,
  UpgradeSensorClassification,
} from '../types';
import {
  extractApiErrorMessage,
  formatJsonValue,
  isModbusProtocol,
} from '../utils/templateFormatting';
import { ConfigurationDiffTable } from './ConfigurationDiffTable';
import { InheritanceConflictPanel } from './InheritanceConflictPanel';
import { RegisterAllocationView } from './RegisterAllocationView';

interface TemplateUpgradeDialogProps {
  open: boolean;
  deviceId: string;
  deviceCode: string;
  currentVersionLabel?: string | null;
  availableVersions: AvailableTemplateVersion[];
  onClose: () => void;
}

function getUpgradeClassColor(cls: UpgradeSensorClassification, theme: Theme): string {
  switch (cls) {
    case 'ADDED':
      return theme.palette.success.main;
    case 'MODIFIED':
      return theme.palette.warning.main;
    case 'REMOVED':
      return theme.palette.secondary.main;
    case 'CONFLICT':
      return theme.palette.error.main;
    case 'CUSTOM':
      return theme.palette.info.main;
    default:
      return theme.palette.text.secondary;
  }
}

export const TemplateUpgradeDialog: FC<TemplateUpgradeDialogProps> = ({
  open,
  deviceId,
  deviceCode,
  currentVersionLabel,
  availableVersions,
  onClose,
}) => {
  const theme = useTheme();
  const { enqueueSnackbar } = useSnackbar();

  const selectableVersions = availableVersions.filter((v) => !v.is_current);
  const newestVersion = selectableVersions.find((v) => v.is_newer) ?? selectableVersions[0];

  const [targetVersionId, setTargetVersionId] = useState('');
  const [deactivateRemoved, setDeactivateRemoved] = useState(true);
  const [updateModified, setUpdateModified] = useState(true);
  const [reason, setReason] = useState('');
  const [preview, setPreview] = useState<TemplateUpgradePreviewResponse | null>(null);
  const [confirmChecked, setConfirmChecked] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const previewMutation = usePreviewTemplateUpgradeMutation();
  const applyMutation = useApplyTemplateUpgradeMutation();

  useEffect(() => {
    if (open) {
      setTargetVersionId(newestVersion?.template_version_id ?? '');
      setDeactivateRemoved(true);
      setUpdateModified(true);
      setReason('');
      setPreview(null);
      setConfirmChecked(false);
      setError(null);
    }
  }, [open, newestVersion?.template_version_id]);

  const handlePreview = async () => {
    if (!targetVersionId) {
      setError('Select a target published template version first.');
      return;
    }
    setError(null);
    setConfirmChecked(false);
    try {
      const res = await previewMutation.mutateAsync({
        deviceId,
        payload: {
          target_version_id: targetVersionId,
          deactivate_removed_sensors: deactivateRemoved,
          update_modified_sensors: updateModified,
        },
      });
      setPreview(res);
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Failed to generate upgrade preview.'));
    }
  };

  const handleApply = async () => {
    if (!preview) return;
    setError(null);
    try {
      const res = await applyMutation.mutateAsync({
        deviceId,
        payload: {
          target_version_id: preview.target_version_id,
          deactivate_removed_sensors: preview.deactivate_removed_sensors,
          update_modified_sensors: preview.update_modified_sensors,
          expected_fingerprint: preview.configuration_fingerprint,
          reason: reason.trim() || undefined,
        },
      });
      enqueueSnackbar(
        res.idempotent_replay
          ? `Device is already on v${res.target_version_label}.`
          : `Upgraded ${res.device_code} to v${res.target_version_label} (+${res.summary.sensors_created + res.summary.sensors_reactivated} sensor(s)). Snapshot captured.`,
        { variant: 'success' }
      );
      onClose();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Failed to apply template upgrade.'));
    }
  };

  const registerPreviewSensors = preview
    ? preview.sensors_plan
        .filter((s) => s.action !== 'DEACTIVATE' && s.action !== 'BLOCK')
        .map((s) => ({
          code: s.code,
          register_mapping: s.register_mapping,
        }))
    : [];

  return (
    <Dialog
      open={open}
      onClose={() => !applyMutation.isPending && onClose()}
      maxWidth="lg"
      fullWidth
    >
      <DialogTitle sx={{ fontWeight: 700 }}>
        Compare Versions &amp; Upgrade — {deviceCode}
      </DialogTitle>
      <DialogContent>
        <Stack spacing={2.5} sx={{ pt: 1 }}>
          <Alert severity="info">
            Current version: <strong>v{currentVersionLabel ?? '—'}</strong>. Preview performs zero
            database writes. Before upgrading, a secret-free configuration snapshot is recorded so
            you can safely roll back.
          </Alert>

          {error && <Alert severity="error">{error}</Alert>}

          {selectableVersions.length === 0 ? (
            <Alert severity="success">
              No other published versions are available for this template. Publish a new version
              first to compare and upgrade.
            </Alert>
          ) : (
            <Grid container spacing={2} sx={{ alignItems: 'center' }}>
              <Grid size={{ xs: 12, md: 6 }}>
                <FormControl fullWidth size="small">
                  <InputLabel>Target Published Version</InputLabel>
                  <Select
                    label="Target Published Version"
                    value={targetVersionId}
                    onChange={(e) => {
                      setTargetVersionId(e.target.value);
                      setPreview(null);
                      setConfirmChecked(false);
                    }}
                  >
                    {selectableVersions.map((v) => (
                      <MenuItem key={v.template_version_id} value={v.template_version_id}>
                        v{v.version_label} (#{v.version_number}) · {v.sensor_count} sensor(s)
                        {v.is_newer ? ' — Newer' : ' — Older'}
                        {v.sensors_added_count > 0 ? ` · +${v.sensors_added_count}` : ''}
                        {v.sensors_modified_count > 0 ? ` · ~${v.sensors_modified_count}` : ''}
                        {v.sensors_removed_count > 0 ? ` · -${v.sensors_removed_count}` : ''}
                      </MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <Stack direction="row" spacing={2} useFlexGap sx={{ flexWrap: 'wrap' }}>
                  <FormControlLabel
                    control={
                      <Checkbox
                        size="small"
                        checked={updateModified}
                        onChange={(e) => {
                          setUpdateModified(e.target.checked);
                          setPreview(null);
                          setConfirmChecked(false);
                        }}
                      />
                    }
                    label={<Typography variant="body2">Update modified sensors</Typography>}
                  />
                  <FormControlLabel
                    control={
                      <Checkbox
                        size="small"
                        checked={deactivateRemoved}
                        onChange={(e) => {
                          setDeactivateRemoved(e.target.checked);
                          setPreview(null);
                          setConfirmChecked(false);
                        }}
                      />
                    }
                    label={<Typography variant="body2">Deactivate removed sensors</Typography>}
                  />
                </Stack>
              </Grid>
            </Grid>
          )}

          {preview && (
            <Stack spacing={2.5}>
              <Paper variant="outlined" sx={{ p: 2 }}>
                <Grid container spacing={2}>
                  <Grid size={{ xs: 6, sm: 2.4 }}>
                    <Typography variant="caption" color="text.secondary">Version Change</Typography>
                    <Typography variant="body2" sx={{ fontWeight: 700, fontFamily: '"IBM Plex Mono", monospace' }}>
                      v{preview.source_version_label} → v{preview.target_version_label}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6, sm: 2.4 }}>
                    <Typography variant="caption" color="text.secondary">Active Sensors</Typography>
                    <Typography variant="h6" sx={{ fontWeight: 700 }}>
                      {preview.metrics.current_active_sensors} → {preview.metrics.proposed_active_sensors}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 4, sm: 2.4 }}>
                    <Typography variant="caption" color="text.secondary">Added / Reactivated</Typography>
                    <Typography variant="h6" sx={{ fontWeight: 700, color: 'success.main' }}>
                      +{preview.metrics.sensors_added}
                      {preview.metrics.sensors_reactivated > 0
                        ? ` (${preview.metrics.sensors_reactivated} react.)`
                        : ''}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 4, sm: 2.4 }}>
                    <Typography variant="caption" color="text.secondary">Modified / Removed</Typography>
                    <Typography variant="h6" sx={{ fontWeight: 700, color: 'warning.main' }}>
                      ~{preview.metrics.sensors_modified} / -{preview.metrics.sensors_removed}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 4, sm: 2.4 }}>
                    <Typography variant="caption" color="text.secondary">Preview Fingerprint</Typography>
                    <Typography variant="caption" sx={{ display: 'block', fontFamily: '"IBM Plex Mono", monospace' }}>
                      {preview.configuration_fingerprint.slice(0, 12)}…
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      mutated: false
                    </Typography>
                  </Grid>
                </Grid>
              </Paper>

              <InheritanceConflictPanel conflicts={preview.conflicts} warnings={preview.warnings} />

              <Box>
                <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
                  Sensor Version Comparison ({preview.sensors_plan.length})
                </Typography>
                <TableContainer component={Paper} variant="outlined">
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell sx={{ fontWeight: 700 }}>Sensor</TableCell>
                        <TableCell sx={{ fontWeight: 700 }}>Classification</TableCell>
                        <TableCell sx={{ fontWeight: 700 }}>Action</TableCell>
                        <TableCell sx={{ fontWeight: 700 }}>Register / Mapping</TableCell>
                        <TableCell sx={{ fontWeight: 700 }}>Differences / Notes</TableCell>
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {preview.sensors_plan.map((s) => {
                        const color = getUpgradeClassColor(s.classification, theme);
                        const rm = s.register_mapping;
                        return (
                          <TableRow key={`${s.code}:${s.existing_sensor_id ?? 'new'}`}>
                            <TableCell>
                              <Typography variant="body2" sx={{ fontWeight: 600 }}>
                                {s.name}
                              </Typography>
                              <Typography
                                variant="caption"
                                color="text.secondary"
                                sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
                              >
                                {s.code}{s.unit ? ` · ${s.unit}` : ''} · {s.source}
                              </Typography>
                            </TableCell>
                            <TableCell>
                              <Chip
                                size="small"
                                label={s.classification}
                                sx={{
                                  fontWeight: 700,
                                  fontSize: '10px',
                                  color,
                                  bgcolor: alpha(color, 0.12),
                                }}
                              />
                            </TableCell>
                            <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontSize: '12px' }}>
                              {s.action}
                            </TableCell>
                            <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontSize: '12px' }}>
                              {rm
                                ? `FC${rm.function_code} U${rm.unit_id} @${rm.register_address} (${rm.data_type.toUpperCase()}×${rm.register_count})`
                                : '—'}
                            </TableCell>
                            <TableCell>
                              {s.changed_fields.length > 0 && (
                                <Stack spacing={0.25}>
                                  {s.changed_fields.map((cf) => (
                                    <Typography
                                      key={cf.field}
                                      variant="caption"
                                      sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
                                    >
                                      {cf.field}: {formatJsonValue(cf.old_value)} → {formatJsonValue(cf.new_value)}
                                    </Typography>
                                  ))}
                                </Stack>
                              )}
                              {s.note && (
                                <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                                  {s.note}
                                </Typography>
                              )}
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Box>

              {isModbusProtocol(preview.device_protocol) && registerPreviewSensors.length > 0 && (
                <Box>
                  <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
                    Proposed Register Allocation
                  </Typography>
                  <RegisterAllocationView sensors={registerPreviewSensors} />
                </Box>
              )}

              <Box>
                <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
                  Preserved Connection Settings &amp; Credentials
                </Typography>
                <ConfigurationDiffTable diffs={preview.preserved_properties} />
              </Box>

              {preview.protocol_diffs.length > 0 && (
                <Box>
                  <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
                    Protocol Configuration Comparison
                  </Typography>
                  <ConfigurationDiffTable diffs={preview.protocol_diffs} />
                </Box>
              )}

              <Divider />

              {preview.can_apply && !preview.already_at_target && (
                <Stack spacing={1.5}>
                  <TextField
                    size="small"
                    fullWidth
                    label="Upgrade Reason / Change Note (Optional)"
                    placeholder="e.g., Add motor current and chamber temperature sensors"
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    slotProps={{ htmlInput: { maxLength: 255 } }}
                  />
                  <FormControlLabel
                    control={
                      <Checkbox
                        checked={confirmChecked}
                        onChange={(e) => setConfirmChecked(e.target.checked)}
                      />
                    }
                    label={
                      <Typography variant="body2">
                        I reviewed the diff above and approve upgrading <strong>{deviceCode}</strong>{' '}
                        from <strong>v{preview.source_version_label}</strong> to{' '}
                        <strong>v{preview.target_version_label}</strong> in the PC1 database.
                      </Typography>
                    }
                  />
                </Stack>
              )}
            </Stack>
          )}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button color="inherit" onClick={onClose} disabled={applyMutation.isPending}>
          Close
        </Button>
        <Button
          variant="outlined"
          onClick={handlePreview}
          disabled={!targetVersionId || previewMutation.isPending || applyMutation.isPending}
        >
          {previewMutation.isPending ? 'Previewing…' : 'Preview Upgrade'}
        </Button>
        <Button
          variant="contained"
          onClick={handleApply}
          disabled={
            !preview?.can_apply ||
            Boolean(preview?.already_at_target) ||
            !confirmChecked ||
            applyMutation.isPending
          }
        >
          {applyMutation.isPending ? 'Upgrading…' : 'Apply Upgrade'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};
