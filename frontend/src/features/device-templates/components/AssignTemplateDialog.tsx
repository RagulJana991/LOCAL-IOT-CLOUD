import { useEffect, useState, type FC } from 'react';
import { useSnackbar } from 'notistack';
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControl,
  Grid,
  InputLabel,
  MenuItem,
  Select,
  Stack,
  TextField,
} from '@mui/material';
import { useDeviceTemplatesQuery } from '../hooks/useDeviceTemplates';
import { useTemplateVersionsQuery } from '../hooks/useTemplateVersions';
import {
  useApplyDeviceTemplateMutation,
  usePreviewExistingDeviceInheritanceMutation,
} from '../hooks/useTemplateAssignments';
import type { TemplateInheritancePlanResponse } from '../types';
import { extractApiErrorMessage, isModbusProtocol } from '../utils/templateFormatting';
import { TemplateConfigurationPreview } from './TemplateConfigurationPreview';
import { TemplateApplicationDialog } from './TemplateApplicationDialog';

interface AssignTemplateDialogProps {
  open: boolean;
  deviceId: string;
  deviceCode: string;
  deviceProtocol: string;
  projectId?: string;
  defaultHost?: string | null;
  onClose: () => void;
}

export const AssignTemplateDialog: FC<AssignTemplateDialogProps> = ({
  open,
  deviceId,
  deviceCode,
  deviceProtocol,
  projectId,
  defaultHost,
  onClose,
}) => {
  const { enqueueSnackbar } = useSnackbar();
  const [templateId, setTemplateId] = useState('');
  const [versionId, setVersionId] = useState('');
  const [host, setHost] = useState(defaultHost ?? '');
  const [port, setPort] = useState('502');
  const [unitId, setUnitId] = useState('');
  const [serialPort, setSerialPort] = useState('');
  const [endpointUrl, setEndpointUrl] = useState('');
  const [plan, setPlan] = useState<TemplateInheritancePlanResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const templatesQuery = useDeviceTemplatesQuery(
    { project_id: projectId || undefined, status: 'ACTIVE', page: 1, page_size: 100 },
    open
  );
  const versionsQuery = useTemplateVersionsQuery(templateId, 'PUBLISHED', open && Boolean(templateId));
  const previewMutation = usePreviewExistingDeviceInheritanceMutation();
  const applyMutation = useApplyDeviceTemplateMutation();

  useEffect(() => {
    if (open) {
      setHost(defaultHost ?? '');
      setPlan(null);
      setError(null);
    }
  }, [open, defaultHost]);

  const handlePreview = async () => {
    if (!versionId) {
      setError('Select a published template version first.');
      return;
    }
    setError(null);
    const deployment: Record<string, unknown> = {};
    if (host.trim()) deployment.host = host.trim();
    if (port.trim() && Number.isFinite(Number(port))) deployment.port = Number(port);
    if (unitId.trim() && Number.isFinite(Number(unitId))) deployment.unit_id = Number(unitId);
    if (serialPort.trim()) deployment.serial_port = serialPort.trim();
    if (endpointUrl.trim()) deployment.endpoint_url = endpointUrl.trim();
    try {
      const result = await previewMutation.mutateAsync({
        deviceId,
        template_version_id: versionId,
        deployment,
      });
      setPlan(result);
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Failed to generate inheritance preview.'));
    }
  };

  const handleApplyConfirm = async () => {
    if (!plan) return;
    setError(null);
    const deployment: Record<string, unknown> = {};
    if (host.trim()) deployment.host = host.trim();
    if (port.trim() && Number.isFinite(Number(port))) deployment.port = Number(port);
    if (unitId.trim() && Number.isFinite(Number(unitId))) deployment.unit_id = Number(unitId);
    if (serialPort.trim()) deployment.serial_port = serialPort.trim();
    if (endpointUrl.trim()) deployment.endpoint_url = endpointUrl.trim();
    try {
      const res = await applyMutation.mutateAsync({
        deviceId,
        payload: {
          template_version_id: plan.template_version_id,
          deployment,
          expected_fingerprint: plan.configuration_fingerprint,
          assignment_source: 'MANUAL',
        },
      });
      setConfirmOpen(false);
      enqueueSnackbar(
        res.idempotent_replay
          ? `Template v${res.version_label} was already applied.`
          : `Applied ${res.template_code} v${res.version_label} (${res.summary.sensors_created} sensor(s) created). Runtime sync remains pending.`,
        { variant: 'success' }
      );
      onClose();
    } catch (err) {
      setConfirmOpen(false);
      setError(extractApiErrorMessage(err, 'Failed to apply template configuration.'));
    }
  };

  return (
    <>
      <Dialog open={open} onClose={() => !applyMutation.isPending && onClose()} maxWidth="md" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>
          Assign &amp; Apply Template — {deviceCode}
        </DialogTitle>
        <DialogContent>
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            <Alert severity="info">
              Select a published template belonging to the same project ({deviceProtocol}). You must
              preview changes and confirm before anything is written to the database.
            </Alert>

            {error && <Alert severity="error">{error}</Alert>}

            <Grid container spacing={2}>
              <Grid size={{ xs: 12, sm: 6 }}>
                <FormControl fullWidth size="small">
                  <InputLabel>Published Template</InputLabel>
                  <Select
                    label="Published Template"
                    value={templateId}
                    onChange={(e) => {
                      setTemplateId(e.target.value);
                      setVersionId('');
                      setPlan(null);
                    }}
                  >
                    {(templatesQuery.data?.items ?? []).map((t) => (
                      <MenuItem key={t.id} value={t.id}>
                        {t.name} ({t.code})
                      </MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <FormControl fullWidth size="small" disabled={!templateId}>
                  <InputLabel>Published Version</InputLabel>
                  <Select
                    label="Published Version"
                    value={versionId}
                    onChange={(e) => {
                      setVersionId(e.target.value);
                      setPlan(null);
                    }}
                  >
                    {(versionsQuery.data ?? []).map((v) => (
                      <MenuItem key={v.id} value={v.id}>
                        v{v.version_number} ({v.version_label}) · {v.connectivity_protocol} · {v.sensor_count} sensor(s)
                      </MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>

              {isModbusProtocol(deviceProtocol) && (
                <>
                  {deviceProtocol === 'MODBUS_TCP' && (
                    <>
                      <Grid size={{ xs: 12, sm: 5 }}>
                        <TextField
                          fullWidth size="small" label="Equipment IP / Host"
                          placeholder="e.g., 192.168.1.50"
                          value={host}
                          onChange={(e) => { setHost(e.target.value); setPlan(null); }}
                        />
                      </Grid>
                      <Grid size={{ xs: 6, sm: 3 }}>
                        <TextField
                          fullWidth size="small" type="number" label="Port"
                          value={port}
                          onChange={(e) => { setPort(e.target.value); setPlan(null); }}
                        />
                      </Grid>
                    </>
                  )}
                  {deviceProtocol === 'MODBUS_RTU' && (
                    <Grid size={{ xs: 12, sm: 8 }}>
                      <TextField
                        fullWidth size="small" label="Serial Port"
                        value={serialPort}
                        onChange={(e) => { setSerialPort(e.target.value); setPlan(null); }}
                      />
                    </Grid>
                  )}
                  <Grid size={{ xs: 6, sm: 4 }}>
                    <TextField
                      fullWidth size="small" type="number" required label="Actual Unit ID"
                      placeholder="1–247"
                      value={unitId}
                      onChange={(e) => { setUnitId(e.target.value); setPlan(null); }}
                      helperText="Explicit equipment slave ID"
                      slotProps={{ htmlInput: { min: 1, max: 247 } }}
                    />
                  </Grid>
                </>
              )}

              {deviceProtocol === 'OPC_UA' && (
                <Grid size={{ xs: 12 }}>
                  <TextField
                    fullWidth size="small" label="OPC UA Endpoint URL"
                    placeholder="opc.tcp://..."
                    value={endpointUrl}
                    onChange={(e) => { setEndpointUrl(e.target.value); setPlan(null); }}
                  />
                </Grid>
              )}
            </Grid>

            {plan && <TemplateConfigurationPreview plan={plan} />}
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button color="inherit" onClick={onClose} disabled={applyMutation.isPending}>
            Cancel
          </Button>
          <Button
            variant="outlined"
            onClick={handlePreview}
            disabled={!versionId || previewMutation.isPending}
          >
            {previewMutation.isPending ? 'Previewing…' : 'Preview Changes'}
          </Button>
          <Button
            variant="contained"
            onClick={() => setConfirmOpen(true)}
            disabled={!plan?.can_apply || applyMutation.isPending}
          >
            Apply Configuration
          </Button>
        </DialogActions>
      </Dialog>

      <TemplateApplicationDialog
        open={confirmOpen}
        plan={plan}
        loading={applyMutation.isPending}
        error={error}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={handleApplyConfirm}
      />
    </>
  );
};
