import { useRef, useState, type FC } from 'react';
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
  Typography,
} from '@mui/material';
import {
  HierarchySelector,
  type HierarchySelection,
} from '../../../components/HierarchySelector/HierarchySelector';
import { useDeviceTemplatesQuery } from '../hooks/useDeviceTemplates';
import { useTemplateVersionsQuery } from '../hooks/useTemplateVersions';
import {
  useCreateDeviceFromTemplateMutation,
  usePreviewDeviceFromTemplateMutation,
} from '../hooks/useTemplateAssignments';
import type { TemplateApplyResultResponse, TemplateInheritancePlanResponse } from '../types';
import { extractApiErrorMessage, isModbusProtocol } from '../utils/templateFormatting';
import { TemplateConfigurationPreview } from './TemplateConfigurationPreview';

interface TemplateDeviceWizardProps {
  open: boolean;
  initialSelection: HierarchySelection;
  onClose: () => void;
  onCreated: (result: TemplateApplyResultResponse) => void;
}

export const TemplateDeviceWizard: FC<TemplateDeviceWizardProps> = ({
  open,
  initialSelection,
  onClose,
  onCreated,
}) => {
  const { enqueueSnackbar } = useSnackbar();
  const submittingRef = useRef(false);
  const [selection, setSelection] = useState<HierarchySelection>(initialSelection);
  const [templateId, setTemplateId] = useState('');
  const [versionId, setVersionId] = useState('');
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [serialNumber, setSerialNumber] = useState('');
  const [firmwareVersion, setFirmwareVersion] = useState('');
  const [host, setHost] = useState('');
  const [port, setPort] = useState('502');
  const [unitId, setUnitId] = useState('');
  const [serialPort, setSerialPort] = useState('');
  const [endpointUrl, setEndpointUrl] = useState('');
  const [idempotencyKey] = useState(() => `dev-tpl-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);

  const [plan, setPlan] = useState<TemplateInheritancePlanResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const templatesQuery = useDeviceTemplatesQuery(
    { project_id: selection.projectId || undefined, status: 'ACTIVE', page: 1, page_size: 100 },
    open && Boolean(selection.projectId)
  );
  const versionsQuery = useTemplateVersionsQuery(templateId, 'PUBLISHED', open && Boolean(templateId));
  const selectedVersion = (versionsQuery.data ?? []).find((v) => v.id === versionId) ?? null;

  const previewMutation = usePreviewDeviceFromTemplateMutation();
  const createMutation = useCreateDeviceFromTemplateMutation();

  const buildPayload = () => {
    const deployment: Record<string, unknown> = {};
    if (host.trim()) deployment.host = host.trim();
    if (port.trim() && Number.isFinite(Number(port))) deployment.port = Number(port);
    if (unitId.trim() && Number.isFinite(Number(unitId))) deployment.unit_id = Number(unitId);
    if (serialPort.trim()) deployment.serial_port = serialPort.trim();
    if (endpointUrl.trim()) deployment.endpoint_url = endpointUrl.trim();
    return {
      gateway_id: selection.gatewayId,
      template_version_id: versionId,
      code: code.trim().toUpperCase(),
      name: name.trim(),
      description: description.trim() || null,
      serial_number: serialNumber.trim() || null,
      firmware_version: firmwareVersion.trim() || null,
      deployment,
    };
  };

  const handlePreview = async () => {
    if (!selection.gatewayId || !versionId || code.trim().length < 2 || name.trim().length < 3) {
      setError('Select gateway, published template version, device code (≥2 chars), and name (≥3 chars).');
      return;
    }
    setError(null);
    try {
      const res = await previewMutation.mutateAsync(buildPayload());
      setPlan(res);
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Preview failed.'));
    }
  };

  const handleCreate = async () => {
    if (!plan?.can_apply || submittingRef.current) return;
    submittingRef.current = true;
    setError(null);
    try {
      const res = await createMutation.mutateAsync({
        payload: {
          ...buildPayload(),
          expected_fingerprint: plan.configuration_fingerprint,
        },
        idempotencyKey,
      });
      enqueueSnackbar(
        `Created device '${res.device_code}' (INACTIVE / PENDING) with ${res.summary.sensors_created} inherited sensor(s). No credentials were issued automatically.`,
        { variant: 'success' }
      );
      onCreated(res);
      onClose();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Failed to create device from template.'));
    } finally {
      submittingRef.current = false;
    }
  };

  return (
    <Dialog open={open} onClose={() => !createMutation.isPending && onClose()} maxWidth="md" fullWidth>
      <DialogTitle sx={{ fontWeight: 700 }}>Create Device From Published Template</DialogTitle>
      <DialogContent>
        <Stack spacing={2.5} sx={{ pt: 1 }}>
          <Alert severity="info">
            New devices created from templates start as <strong>INACTIVE / PENDING</strong> with
            inherited sensors, capabilities, and protocol defaults. Operational credentials and PC2
            runtime synchronization remain separate steps.
          </Alert>

          {error && <Alert severity="error">{error}</Alert>}

          <div>
            <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, display: 'block', mb: 1 }}>
              1. Organization → Tenant → Project → Gateway
            </Typography>
            <HierarchySelector
              selection={selection}
              onChange={(next) => {
                setSelection(next);
                setTemplateId('');
                setVersionId('');
                setPlan(null);
              }}
              maxDepth="gateway"
            />
          </div>

          <Grid container spacing={2}>
            <Grid size={{ xs: 12, sm: 6 }}>
              <FormControl fullWidth size="small" disabled={!selection.projectId}>
                <InputLabel>2. Published Template</InputLabel>
                <Select
                  label="2. Published Template"
                  value={templateId}
                  onChange={(e) => { setTemplateId(e.target.value); setVersionId(''); setPlan(null); }}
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
                <InputLabel>3. Published Version</InputLabel>
                <Select
                  label="3. Published Version"
                  value={versionId}
                  onChange={(e) => { setVersionId(e.target.value); setPlan(null); }}
                >
                  {(versionsQuery.data ?? []).map((v) => (
                    <MenuItem key={v.id} value={v.id}>
                      v{v.version_number} ({v.version_label}) · {v.connectivity_protocol} · {v.sensor_count} sensor(s)
                    </MenuItem>
                  ))}
                </Select>
              </FormControl>
            </Grid>

            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField
                fullWidth required size="small" label="Device Code"
                placeholder="e.g., 3DP-LINE-01"
                value={code}
                onChange={(e) => { setCode(e.target.value.toUpperCase()); setPlan(null); }}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 8 }}>
              <TextField
                fullWidth required size="small" label="Device Name"
                placeholder="e.g., Production 3D Printer 01"
                value={name}
                onChange={(e) => { setName(e.target.value); setPlan(null); }}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField
                fullWidth size="small" label="Serial Number (device-specific)"
                value={serialNumber}
                onChange={(e) => setSerialNumber(e.target.value)}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField
                fullWidth size="small" label="Firmware Version (optional)"
                value={firmwareVersion}
                onChange={(e) => setFirmwareVersion(e.target.value)}
              />
            </Grid>

            {selectedVersion && isModbusProtocol(selectedVersion.connectivity_protocol) && (
              <>
                {selectedVersion.connectivity_protocol === 'MODBUS_TCP' && (
                  <>
                    <Grid size={{ xs: 12, sm: 5 }}>
                      <TextField
                        fullWidth required size="small" label="Equipment IP / Host"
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
                {selectedVersion.connectivity_protocol === 'MODBUS_RTU' && (
                  <Grid size={{ xs: 12, sm: 8 }}>
                    <TextField
                      fullWidth required size="small" label="Serial Port"
                      value={serialPort}
                      onChange={(e) => { setSerialPort(e.target.value); setPlan(null); }}
                    />
                  </Grid>
                )}
                <Grid size={{ xs: 6, sm: 4 }}>
                  <TextField
                    fullWidth required size="small" type="number" label="Actual Unit ID (1–247)"
                    value={unitId}
                    onChange={(e) => { setUnitId(e.target.value); setPlan(null); }}
                    slotProps={{ htmlInput: { min: 1, max: 247 } }}
                  />
                </Grid>
              </>
            )}

            {selectedVersion?.connectivity_protocol === 'OPC_UA' && (
              <Grid size={{ xs: 12 }}>
                <TextField
                  fullWidth required size="small" label="OPC UA Endpoint URL"
                  placeholder="opc.tcp://..."
                  value={endpointUrl}
                  onChange={(e) => { setEndpointUrl(e.target.value); setPlan(null); }}
                />
              </Grid>
            )}

            <Grid size={{ xs: 12 }}>
              <TextField
                fullWidth size="small" label="Description (optional)"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </Grid>
          </Grid>

          {plan && <TemplateConfigurationPreview plan={plan} />}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button color="inherit" onClick={onClose} disabled={createMutation.isPending}>
          Cancel
        </Button>
        <Button
          variant="outlined"
          onClick={handlePreview}
          disabled={!versionId || previewMutation.isPending}
        >
          {previewMutation.isPending ? 'Generating Preview…' : 'Preview Inherited Config'}
        </Button>
        <Button
          variant="contained"
          onClick={handleCreate}
          disabled={!plan?.can_apply || createMutation.isPending}
        >
          {createMutation.isPending ? 'Creating…' : 'Create Device'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};
