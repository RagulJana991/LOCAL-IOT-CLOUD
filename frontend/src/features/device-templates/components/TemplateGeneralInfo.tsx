import type { FC } from 'react';
import {
  Alert,
  FormControl,
  Grid,
  InputLabel,
  MenuItem,
  Select,
  TextField,
  Typography,
} from '@mui/material';

export interface GeneralInfoValue {
  orgId: string;
  tenantId: string;
  projectId: string;
  name: string;
  code: string;
  manufacturer: string;
  model: string;
  description: string;
}

interface TemplateGeneralInfoProps {
  value: GeneralInfoValue;
  onChange: (next: GeneralInfoValue) => void;
  organizations: Array<{ id: string; name: string }>;
  tenants: Array<{ id: string; name: string; organization_id: string }>;
  projects: Array<{ id: string; name: string; tenant_id: string }>;
  errors?: Record<string, string>;
  lockedIdentity?: boolean;
}

export const TemplateGeneralInfo: FC<TemplateGeneralInfoProps> = ({
  value,
  onChange,
  organizations,
  tenants,
  projects,
  errors = {},
  lockedIdentity = false,
}) => {
  const filteredTenants = value.orgId
    ? tenants.filter((t) => t.organization_id === value.orgId)
    : tenants;
  const filteredProjects = value.tenantId
    ? projects.filter((p) => p.tenant_id === value.tenantId)
    : value.orgId
    ? projects.filter((p) => filteredTenants.some((t) => t.id === p.tenant_id))
    : projects;

  return (
    <Grid container spacing={2.5}>
      <Grid size={{ xs: 12 }}>
        <Typography variant="h6" sx={{ fontWeight: 700, mb: 0.5 }}>
          General Information
        </Typography>
        <Typography variant="body2" color="text.secondary">
          Define the catalog identity and project ownership for this reusable equipment blueprint.
        </Typography>
      </Grid>

      {lockedIdentity && (
        <Grid size={{ xs: 12 }}>
          <Alert severity="info">
            This template has already been saved as a draft. Project ownership and template code are
            locked; you can continue editing metadata, protocol settings, and sensors.
          </Alert>
        </Grid>
      )}

      <Grid size={{ xs: 12, sm: 4 }}>
        <FormControl fullWidth size="small" disabled={lockedIdentity}>
          <InputLabel>Organization</InputLabel>
          <Select
            label="Organization"
            value={value.orgId}
            onChange={(e) =>
              onChange({ ...value, orgId: e.target.value, tenantId: '', projectId: '' })
            }
          >
            <MenuItem value="">All Organizations</MenuItem>
            {organizations.map((o) => (
              <MenuItem key={o.id} value={o.id}>
                {o.name}
              </MenuItem>
            ))}
          </Select>
        </FormControl>
      </Grid>

      <Grid size={{ xs: 12, sm: 4 }}>
        <FormControl fullWidth size="small" disabled={lockedIdentity || filteredTenants.length === 0}>
          <InputLabel>Tenant</InputLabel>
          <Select
            label="Tenant"
            value={value.tenantId}
            onChange={(e) => onChange({ ...value, tenantId: e.target.value, projectId: '' })}
          >
            <MenuItem value="">All Tenants</MenuItem>
            {filteredTenants.map((t) => (
              <MenuItem key={t.id} value={t.id}>
                {t.name}
              </MenuItem>
            ))}
          </Select>
        </FormControl>
      </Grid>

      <Grid size={{ xs: 12, sm: 4 }}>
        <FormControl fullWidth size="small" required error={Boolean(errors.projectId)} disabled={lockedIdentity}>
          <InputLabel>Project</InputLabel>
          <Select
            label="Project"
            value={value.projectId}
            onChange={(e) => onChange({ ...value, projectId: e.target.value })}
          >
            {filteredProjects.map((p) => (
              <MenuItem key={p.id} value={p.id}>
                {p.name}
              </MenuItem>
            ))}
          </Select>
          {errors.projectId && (
            <Typography variant="caption" color="error" sx={{ mt: 0.5, mx: 1.5 }}>
              {errors.projectId}
            </Typography>
          )}
        </FormControl>
      </Grid>

      <Grid size={{ xs: 12, md: 6 }}>
        <TextField
          fullWidth
          required
          label="Template Name"
          placeholder="e.g., Industrial 3D Printer"
          value={value.name}
          onChange={(e) => onChange({ ...value, name: e.target.value })}
          error={Boolean(errors.name)}
          helperText={errors.name || 'Human-readable name shown in the Template Library.'}
        />
      </Grid>

      <Grid size={{ xs: 12, md: 6 }}>
        <TextField
          fullWidth
          required
          disabled={lockedIdentity}
          label="Template Code"
          placeholder="e.g., TPL-3DP-001"
          value={value.code}
          onChange={(e) => onChange({ ...value, code: e.target.value.toUpperCase() })}
          error={Boolean(errors.code)}
          helperText={errors.code || 'Unique per project (2–64 chars: A-Z, 0-9, ., _, -).'}
          slotProps={{
            input: { sx: { fontFamily: '"IBM Plex Mono", monospace' } },
          }}
        />
      </Grid>

      <Grid size={{ xs: 12, md: 6 }}>
        <TextField
          fullWidth
          label="Manufacturer"
          placeholder="e.g., Generic Additive"
          value={value.manufacturer}
          onChange={(e) => onChange({ ...value, manufacturer: e.target.value })}
        />
      </Grid>

      <Grid size={{ xs: 12, md: 6 }}>
        <TextField
          fullWidth
          label="Equipment Model"
          placeholder="e.g., ProPrint-X1"
          value={value.model}
          onChange={(e) => onChange({ ...value, model: e.target.value })}
        />
      </Grid>

      <Grid size={{ xs: 12 }}>
        <TextField
          fullWidth
          multiline
          minRows={3}
          label="Description"
          placeholder="Describe the equipment class, typical operating context, and monitoring purpose..."
          value={value.description}
          onChange={(e) => onChange({ ...value, description: e.target.value })}
          error={Boolean(errors.description)}
          helperText={errors.description || 'Do not include credentials, IP addresses, or device serial numbers.'}
        />
      </Grid>
    </Grid>
  );
};
