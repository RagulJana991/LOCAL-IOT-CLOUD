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
import {
  useApplyTemplateRollbackMutation,
  usePreviewTemplateRollbackMutation,
} from '../hooks/useTemplateAssignments';
import type {
  RollbackSensorPlanEntry,
  TemplateRollbackPreviewResponse,
  TemplateSnapshotSummary,
} from '../types';
import { extractApiErrorMessage, formatDateTime } from '../utils/templateFormatting';
import { ConfigurationDiffTable } from './ConfigurationDiffTable';

interface TemplateRollbackDialogProps {
  open: boolean;
  deviceId: string;
  deviceCode: string;
  snapshots: TemplateSnapshotSummary[];
  initialSnapshotId?: string | null;
  onClose: () => void;
}

export const TemplateRollbackDialog: FC<TemplateRollbackDialogProps> = ({
  open,
  deviceId,
  deviceCode,
  snapshots,
  initialSnapshotId,
  onClose,
}) => {
  const { enqueueSnackbar } = useSnackbar();
  const [snapshotId, setSnapshotId] = useState('');
  const [reason, setReason] = useState('');
  const [preview, setPreview] = useState<TemplateRollbackPreviewResponse | null>(null);
  const [confirmChecked, setConfirmChecked] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const previewMutation = usePreviewTemplateRollbackMutation();
  const applyMutation = useApplyTemplateRollbackMutation();

  const eligible = snapshots.filter((s) => s.can_rollback);

  useEffect(() => {
    if (open) {
      const preferred =
        initialSnapshotId ||
        eligible.find((s) => s.snapshot_type === 'PRE_UPGRADE')?.id ||
        eligible[0]?.id ||
        '';
      setSnapshotId(preferred);
      setReason('');
      setPreview(null);
      setConfirmChecked(false);
      setError(null);
    }
  }, [open, initialSnapshotId, snapshots.length]);

  const handlePreview = async () => {
    if (!snapshotId) {
      setError('Select a configuration snapshot first.');
      return;
    }
    setError(null);
    setConfirmChecked(false);
    try {
      const res = await previewMutation.mutateAsync({
        deviceId,
        payload: { snapshot_id: snapshotId },
      });
      setPreview(res);
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Failed to generate rollback preview.'));
    }
  };

  const handleRollback = async () => {
    if (!preview) return;
    setError(null);
    try {
      const res = await applyMutation.mutateAsync({
        deviceId,
        payload: {
          snapshot_id: preview.snapshot_id,
          expected_fingerprint: preview.configuration_fingerprint,
          reason: reason.trim() || undefined,
        },
      });
      enqueueSnackbar(
        res.idempotent_replay
          ? `Device already matches snapshot v${res.restored_version_label}.`
          : `Rolled back ${res.device_code} to v${res.restored_version_label} (${res.summary.sensors_deactivated} deactivated, ${res.summary.sensors_reactivated} reactivated).`,
        { variant: 'success' }
      );
      onClose();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Failed to roll back template configuration.'));
    }
  };

  const renderSensorRows = (entries: RollbackSensorPlanEntry[], chipColor: 'error' | 'success' | 'warning' | 'info') =>
    entries.map((s) => (
      <TableRow key={`${s.action}:${s.code}`}>
        <TableCell>
          <Typography variant="body2" sx={{ fontWeight: 600 }}>
            {s.name}
          </Typography>
          <Typography variant="caption" color="text.secondary" sx={{ fontFamily: '"IBM Plex Mono", monospace' }}>
            {s.code} · {s.source}
          </Typography>
        </TableCell>
        <TableCell>
          <Chip size="small" color={chipColor} variant="outlined" label={s.action} />
        </TableCell>
        <TableCell>
          <Typography variant="caption" color="text.secondary">
            {s.note || '—'}
          </Typography>
        </TableCell>
      </TableRow>
    ));

  return (
    <Dialog
      open={open}
      onClose={() => !applyMutation.isPending && onClose()}
      maxWidth="md"
      fullWidth
    >
      <DialogTitle sx={{ fontWeight: 700 }}>
        Controlled Rollback — {deviceCode}
      </DialogTitle>
      <DialogContent>
        <Stack spacing={2.5} sx={{ pt: 1 }}>
          <Alert severity="warning">
            Rollback restores a previous snapshot while preserving historical telemetry, device
            identity, credentials, manual sensors, and connection settings. Sensors introduced by an
            upgrade are safely deactivated (never permanently deleted).
          </Alert>

          {error && <Alert severity="error">{error}</Alert>}

          <FormControl fullWidth size="small" disabled={eligible.length === 0}>
            <InputLabel>Configuration Snapshot</InputLabel>
            <Select
              label="Configuration Snapshot"
              value={snapshotId}
              onChange={(e) => {
                setSnapshotId(e.target.value);
                setPreview(null);
                setConfirmChecked(false);
              }}
            >
              {eligible.map((s) => (
                <MenuItem key={s.id} value={s.id}>
                  [{s.snapshot_type}] v{s.version_label} ({s.active_sensor_count} active sensor(s)) ·{' '}
                  {formatDateTime(s.created_at)}
                </MenuItem>
              ))}
            </Select>
          </FormControl>

          {preview && (
            <Stack spacing={2.5}>
              <Paper variant="outlined" sx={{ p: 2 }}>
                <Grid container spacing={2}>
                  <Grid size={{ xs: 6, sm: 3 }}>
                    <Typography variant="caption" color="text.secondary">Version Restore</Typography>
                    <Typography variant="body2" sx={{ fontWeight: 700, fontFamily: '"IBM Plex Mono", monospace' }}>
                      v{preview.current_version_label ?? '—'} → v{preview.restore_version_label}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6, sm: 3 }}>
                    <Typography variant="caption" color="text.secondary">Active Sensors</Typography>
                    <Typography variant="h6" sx={{ fontWeight: 700 }}>
                      {preview.current_active_sensors} → {preview.restored_active_sensors}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6, sm: 3 }}>
                    <Typography variant="caption" color="text.secondary">To Deactivate</Typography>
                    <Typography variant="h6" sx={{ fontWeight: 700, color: 'error.main' }}>
                      {preview.sensors_to_deactivate.length}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6, sm: 3 }}>
                    <Typography variant="caption" color="text.secondary">Snapshot Hash</Typography>
                    <Typography variant="caption" sx={{ display: 'block', fontFamily: '"IBM Plex Mono", monospace' }}>
                      {preview.snapshot_hash.slice(0, 12)}…
                    </Typography>
                  </Grid>
                </Grid>
              </Paper>

              {preview.already_at_snapshot && (
                <Alert severity="success">
                  Device already matches the selected snapshot configuration.
                </Alert>
              )}

              {(preview.sensors_to_deactivate.length > 0 ||
                preview.sensors_to_reactivate.length > 0 ||
                preview.sensors_to_restore.length > 0 ||
                preview.sensors_preserved_manual.length > 0) && (
                <Box>
                  <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
                    Planned Sensor Actions
                  </Typography>
                  <TableContainer component={Paper} variant="outlined">
                    <Table size="small">
                      <TableHead>
                        <TableRow>
                          <TableCell sx={{ fontWeight: 700 }}>Sensor</TableCell>
                          <TableCell sx={{ fontWeight: 700 }}>Action</TableCell>
                          <TableCell sx={{ fontWeight: 700 }}>Details</TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {renderSensorRows(preview.sensors_to_deactivate, 'error')}
                        {renderSensorRows(preview.sensors_to_reactivate, 'success')}
                        {renderSensorRows(preview.sensors_to_restore, 'warning')}
                        {renderSensorRows(preview.sensors_preserved_manual, 'info')}
                      </TableBody>
                    </Table>
                  </TableContainer>
                </Box>
              )}

              <Box>
                <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
                  Preserved Settings &amp; Credentials
                </Typography>
                <ConfigurationDiffTable diffs={preview.preserved_properties} />
              </Box>

              <Divider />

              {preview.can_rollback && !preview.already_at_snapshot && (
                <Stack spacing={1.5}>
                  <TextField
                    size="small"
                    fullWidth
                    label="Rollback Reason (Optional)"
                    placeholder="e.g., Restore validated v1.0.0 baseline"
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
                        I confirm rolling back <strong>{deviceCode}</strong> to{' '}
                        <strong>v{preview.restore_version_label}</strong>. Historical telemetry and
                        credentials will be preserved.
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
          Cancel
        </Button>
        <Button
          variant="outlined"
          onClick={handlePreview}
          disabled={!snapshotId || previewMutation.isPending || applyMutation.isPending}
        >
          {previewMutation.isPending ? 'Previewing…' : 'Preview Rollback'}
        </Button>
        <Button
          variant="contained"
          color="warning"
          onClick={handleRollback}
          disabled={
            !preview?.can_rollback ||
            Boolean(preview?.already_at_snapshot) ||
            !confirmChecked ||
            applyMutation.isPending
          }
        >
          {applyMutation.isPending ? 'Rolling Back…' : 'Confirm Rollback'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};
