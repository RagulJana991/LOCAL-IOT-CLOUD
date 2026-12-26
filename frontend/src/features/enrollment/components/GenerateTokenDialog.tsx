import { useEffect, useState, type FC, type FormEvent } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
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
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material';
import { useOrganizationsQuery } from '../../organizations/hooks/useOrganizations';
import { useTenantsQuery } from '../../tenants/hooks/useTenants';
import { useProjectsQuery } from '../../projects/hooks/useProjects';
import { useGatewaysQuery } from '../../gateways/hooks/useGateways';
import type { EnrollmentTokenCreatePayload } from '../types';

type ExpirationMode = 'hours' | 'datetime';

const HOUR_PRESETS = [
  { label: '1h', value: 1 },
  { label: '24h', value: 24 },
  { label: '7d', value: 24 * 7 },
  { label: '30d', value: 24 * 30 },
];

function defaultDateTimeLocalValue(): string {
  const date = new Date(Date.now() + 24 * 60 * 60 * 1000);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`;
}

export interface GenerateTokenSubmitMeta {
  projectLabel?: string;
  gatewayLabel?: string;
}

interface GenerateTokenDialogProps {
  open: boolean;
  submitting?: boolean;
  errorMessage?: string | null;
  onClose: () => void;
  onSubmit: (payload: EnrollmentTokenCreatePayload, meta: GenerateTokenSubmitMeta) => void;
}

export const GenerateTokenDialog: FC<GenerateTokenDialogProps> = ({
  open,
  submitting = false,
  errorMessage,
  onClose,
  onSubmit,
}) => {
  const [name, setName] = useState('Enrollment Token');
  const [orgId, setOrgId] = useState('');
  const [tenantId, setTenantId] = useState('');
  const [projectId, setProjectId] = useState('');
  const [gatewayId, setGatewayId] = useState('');
  const [expirationMode, setExpirationMode] = useState<ExpirationMode>('hours');
  const [expiresInHours, setExpiresInHours] = useState('24');
  const [expiresAtLocal, setExpiresAtLocal] = useState(defaultDateTimeLocalValue);
  const [maxUses, setMaxUses] = useState('1');
  const [validationError, setValidationError] = useState<string | null>(null);

  const orgsQuery = useOrganizationsQuery(1, 200, {});
  const tenantsQuery = useTenantsQuery(orgId, 1, 200, {});
  const projectsQuery = useProjectsQuery(tenantId, 1, 200, {});
  const gatewaysQuery = useGatewaysQuery(projectId, 1, 200, {});

  const orgItems = orgsQuery.data?.items;
  const tenantItems = tenantsQuery.data?.items;
  const projectItems = projectsQuery.data?.items;
  const gatewayItems = gatewaysQuery.data?.items;

  const orgs = orgItems ?? [];
  const tenants = orgId ? tenantItems ?? [] : [];
  const projects = tenantId ? projectItems ?? [] : [];
  const gateways = projectId ? gatewayItems ?? [] : [];

  // Reset transient errors and defaults when opening
  useEffect(() => {
    if (open) {
      setValidationError(null);
      setExpiresAtLocal(defaultDateTimeLocalValue());
    }
  }, [open]);

  // Auto-select single authorized org / tenant to reduce unnecessary clicks
  useEffect(() => {
    if (open && !orgId && orgItems && orgItems.length === 1) {
      setOrgId(orgItems[0].id);
    }
  }, [open, orgId, orgItems]);

  useEffect(() => {
    if (open && orgId && !tenantId && tenantItems && tenantItems.length === 1) {
      setTenantId(tenantItems[0].id);
    }
  }, [open, orgId, tenantId, tenantItems]);

  const handleResetAndClose = () => {
    setValidationError(null);
    setName('Enrollment Token');
    setOrgId('');
    setTenantId('');
    setProjectId('');
    setGatewayId('');
    setExpirationMode('hours');
    setExpiresInHours('24');
    setMaxUses('1');
    onClose();
  };

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    setValidationError(null);

    const trimmedName = name.trim();
    if (!trimmedName) {
      setValidationError('Token name is required.');
      return;
    }
    if (trimmedName.length > 150) {
      setValidationError('Token name must be 150 characters or fewer.');
      return;
    }
    if (!projectId) {
      setValidationError('Select an organization, tenant, and project.');
      return;
    }
    if (!gatewayId) {
      setValidationError('Select a target gateway.');
      return;
    }

    const parsedMaxUses = Number(maxUses);
    if (!Number.isInteger(parsedMaxUses) || parsedMaxUses < 1 || parsedMaxUses > 10000) {
      setValidationError('Maximum registrations must be a whole number between 1 and 10,000.');
      return;
    }

    const payload: EnrollmentTokenCreatePayload = {
      name: trimmedName,
      project_id: projectId,
      gateway_id: gatewayId,
      max_uses: parsedMaxUses,
    };

    if (expirationMode === 'hours') {
      const parsedHours = Number(expiresInHours);
      if (!Number.isInteger(parsedHours) || parsedHours < 1 || parsedHours > 8760) {
        setValidationError('Expiration hours must be a whole number between 1 and 8,760 (1 year).');
        return;
      }
      payload.expires_in_hours = parsedHours;
    } else {
      if (!expiresAtLocal) {
        setValidationError('Select an expiration date and time.');
        return;
      }
      const parsedDate = new Date(expiresAtLocal);
      if (Number.isNaN(parsedDate.getTime())) {
        setValidationError('Expiration date/time is invalid.');
        return;
      }
      if (parsedDate.getTime() <= Date.now()) {
        setValidationError('Expiration date/time must be in the future.');
        return;
      }
      payload.expires_at = parsedDate.toISOString();
    }

    const selectedProject = projects.find((p) => p.id === projectId);
    const selectedGateway = gateways.find((g) => g.id === gatewayId);

    onSubmit(payload, {
      projectLabel: selectedProject ? `${selectedProject.name} (${selectedProject.code})` : undefined,
      gatewayLabel: selectedGateway ? `${selectedGateway.name} (${selectedGateway.code})` : undefined,
    });
  };

  return (
    <Dialog open={open} onClose={submitting ? undefined : handleResetAndClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ fontWeight: 700, pb: 1 }}>
        Generate Enrollment Token
        <Typography variant="body2" color="text.secondary" sx={{ fontWeight: 400, mt: 0.25 }}>
          Issue a scoped, expiring bearer token for a target project and gateway. The secret is shown only once.
        </Typography>
      </DialogTitle>

      <form onSubmit={handleFormSubmit} noValidate>
        <DialogContent dividers>
          <Stack spacing={2.5}>
            {(validationError || errorMessage) && (
              <Alert severity="error">{validationError || errorMessage}</Alert>
            )}

            <TextField
              label="Token Name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              fullWidth
              required
              size="small"
              disabled={submitting}
              slotProps={{ htmlInput: { maxLength: 150 } }}
              helperText="A descriptive label to identify this token in lists and audit logs."
            />

            <Grid container spacing={2}>
              <Grid size={{ xs: 12, sm: 6 }}>
                <FormControl fullWidth size="small" required disabled={submitting || orgsQuery.isLoading}>
                  <InputLabel id="enroll-gen-org-label">Organization</InputLabel>
                  <Select
                    labelId="enroll-gen-org-label"
                    label="Organization"
                    value={orgId}
                    onChange={(e) => {
                      setOrgId(e.target.value);
                      setTenantId('');
                      setProjectId('');
                      setGatewayId('');
                    }}
                  >
                    <MenuItem value="">— Select organization —</MenuItem>
                    {orgs.map((org) => (
                      <MenuItem key={org.id} value={org.id}>
                        {org.name}
                      </MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>

              <Grid size={{ xs: 12, sm: 6 }}>
                <FormControl
                  fullWidth
                  size="small"
                  required
                  disabled={submitting || !orgId || tenantsQuery.isLoading}
                >
                  <InputLabel id="enroll-gen-tenant-label">Tenant</InputLabel>
                  <Select
                    labelId="enroll-gen-tenant-label"
                    label="Tenant"
                    value={tenantId}
                    onChange={(e) => {
                      setTenantId(e.target.value);
                      setProjectId('');
                      setGatewayId('');
                    }}
                  >
                    <MenuItem value="">— Select tenant —</MenuItem>
                    {tenants.map((tenant) => (
                      <MenuItem key={tenant.id} value={tenant.id}>
                        {tenant.name}
                      </MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>

              <Grid size={{ xs: 12, sm: 6 }}>
                <FormControl
                  fullWidth
                  size="small"
                  required
                  disabled={submitting || !tenantId || projectsQuery.isLoading}
                >
                  <InputLabel id="enroll-gen-project-label">Project</InputLabel>
                  <Select
                    labelId="enroll-gen-project-label"
                    label="Project"
                    value={projectId}
                    onChange={(e) => {
                      setProjectId(e.target.value);
                      setGatewayId('');
                    }}
                  >
                    <MenuItem value="">— Select project —</MenuItem>
                    {projects.map((project) => (
                      <MenuItem key={project.id} value={project.id}>
                        {project.name} ({project.code})
                      </MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>

              <Grid size={{ xs: 12, sm: 6 }}>
                <FormControl
                  fullWidth
                  size="small"
                  required
                  disabled={submitting || !projectId || gatewaysQuery.isLoading}
                >
                  <InputLabel id="enroll-gen-gateway-label">Gateway</InputLabel>
                  <Select
                    labelId="enroll-gen-gateway-label"
                    label="Gateway"
                    value={gatewayId}
                    onChange={(e) => setGatewayId(e.target.value)}
                  >
                    <MenuItem value="">— Select gateway —</MenuItem>
                    {gateways.map((gateway) => (
                      <MenuItem key={gateway.id} value={gateway.id}>
                        {gateway.name} ({gateway.protocol})
                      </MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
            </Grid>

            {(orgsQuery.isLoading ||
              tenantsQuery.isLoading ||
              projectsQuery.isLoading ||
              gatewaysQuery.isLoading) && (
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <CircularProgress size={16} />
                <Typography variant="caption" color="text.secondary">
                  Loading authorized hierarchy…
                </Typography>
              </Box>
            )}

            {orgsQuery.isError && (
              <Alert severity="warning">
                Could not load organizations. Please check your permissions and try again.
              </Alert>
            )}

            {projectId && !gatewaysQuery.isLoading && gateways.length === 0 && (
              <Alert severity="info">
                This project does not have any gateways yet. Create a gateway before issuing an enrollment token.
              </Alert>
            )}

            <Box>
              <Stack
                direction={{ xs: 'column', sm: 'row' }}
                spacing={1.5}
                sx={{
                  alignItems: { xs: 'flex-start', sm: 'center' },
                  justifyContent: 'space-between',
                  mb: 1.5,
                }}
              >
                <Typography variant="subtitle2" sx={{ fontWeight: 600 }}>
                  Expiration
                </Typography>
                <ToggleButtonGroup
                  size="small"
                  exclusive
                  value={expirationMode}
                  onChange={(_e, next: ExpirationMode | null) => {
                    if (next) {
                      setExpirationMode(next);
                      setValidationError(null);
                    }
                  }}
                  disabled={submitting}
                >
                  <ToggleButton value="hours">Duration (hours)</ToggleButton>
                  <ToggleButton value="datetime">Specific date &amp; time</ToggleButton>
                </ToggleButtonGroup>
              </Stack>

              {expirationMode === 'hours' ? (
                <Stack spacing={1.25}>
                  <TextField
                    label="Expires In (Hours)"
                    type="number"
                    size="small"
                    value={expiresInHours}
                    onChange={(e) => setExpiresInHours(e.target.value)}
                    disabled={submitting}
                    slotProps={{ htmlInput: { min: 1, max: 8760, step: 1 } }}
                    helperText="Valid range: 1 to 8,760 hours (1 year)."
                    fullWidth
                  />
                  <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
                    {HOUR_PRESETS.map((preset) => (
                      <Chip
                        key={preset.value}
                        label={preset.label}
                        size="small"
                        clickable
                        color={Number(expiresInHours) === preset.value ? 'primary' : 'default'}
                        variant={Number(expiresInHours) === preset.value ? 'filled' : 'outlined'}
                        onClick={() => setExpiresInHours(String(preset.value))}
                        disabled={submitting}
                      />
                    ))}
                  </Stack>
                </Stack>
              ) : (
                <TextField
                  label="Expiration Date & Time (Local)"
                  type="datetime-local"
                  size="small"
                  value={expiresAtLocal}
                  onChange={(e) => setExpiresAtLocal(e.target.value)}
                  disabled={submitting}
                  slotProps={{ inputLabel: { shrink: true } }}
                  helperText="Converted to UTC when submitted."
                  fullWidth
                />
              )}
            </Box>

            <TextField
              label="Maximum Registrations"
              type="number"
              size="small"
              value={maxUses}
              onChange={(e) => setMaxUses(e.target.value)}
              disabled={submitting}
              slotProps={{ htmlInput: { min: 1, max: 10000, step: 1 } }}
              helperText="How many distinct devices may enroll with this token (1–10,000)."
              fullWidth
            />
          </Stack>
        </DialogContent>

        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button onClick={handleResetAndClose} color="inherit" disabled={submitting}>
            Cancel
          </Button>
          <Button type="submit" variant="contained" disabled={submitting || !gatewayId}>
            {submitting ? 'Generating…' : 'Generate Token'}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
};
