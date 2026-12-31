import type { FC } from 'react';
import {
  Box,
  FormControl,
  Grid,
  IconButton,
  InputAdornment,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
} from '@mui/material';
import {
  GridView as GridViewIcon,
  Refresh as RefreshIcon,
  Search as SearchIcon,
  ViewList as TableViewIcon,
} from '@mui/icons-material';
import type { ConnectivityProtocol, TemplateCategory, TemplateStatus } from '../types';
import {
  CONNECTIVITY_PROTOCOL_OPTIONS,
  TEMPLATE_CATEGORY_OPTIONS,
} from '../utils/templateFormatting';

export interface ProjectOption {
  id: string;
  name: string;
  code?: string;
}

interface TemplateFiltersProps {
  search: string;
  onSearchChange: (value: string) => void;
  orgId: string;
  onOrgChange: (value: string) => void;
  organizations: ProjectOption[];
  tenantId: string;
  onTenantChange: (value: string) => void;
  tenants: Array<ProjectOption & { organization_id: string }>;
  projectId: string;
  onProjectChange: (value: string) => void;
  projects: Array<ProjectOption & { tenant_id?: string }>;
  status: TemplateStatus | '';
  onStatusChange: (value: TemplateStatus | '') => void;
  protocol: ConnectivityProtocol | '';
  onProtocolChange: (value: ConnectivityProtocol | '') => void;
  category: TemplateCategory | '';
  onCategoryChange: (value: TemplateCategory | '') => void;
  viewMode: 'grid' | 'table';
  onViewModeChange: (mode: 'grid' | 'table') => void;
  onRefresh: () => void;
  refreshing?: boolean;
}

export const TemplateFilters: FC<TemplateFiltersProps> = ({
  search,
  onSearchChange,
  orgId,
  onOrgChange,
  organizations,
  tenantId,
  onTenantChange,
  tenants,
  projectId,
  onProjectChange,
  projects,
  status,
  onStatusChange,
  protocol,
  onProtocolChange,
  category,
  onCategoryChange,
  viewMode,
  onViewModeChange,
  onRefresh,
  refreshing = false,
}) => {
  return (
    <Paper sx={{ p: 2, mb: 3 }}>
      <Grid container spacing={2} sx={{ alignItems: 'center' }}>
        <Grid size={{ xs: 12, md: 4 }}>
          <TextField
            fullWidth
            size="small"
            placeholder="Search templates by name, code, manufacturer, or model..."
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            slotProps={{
              input: {
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon fontSize="small" color="action" />
                  </InputAdornment>
                ),
              },
            }}
          />
        </Grid>

        <Grid size={{ xs: 12, sm: 4, md: 2 }}>
          <FormControl fullWidth size="small">
            <InputLabel>Organization</InputLabel>
            <Select
              label="Organization"
              value={orgId}
              onChange={(e) => onOrgChange(e.target.value)}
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

        <Grid size={{ xs: 12, sm: 4, md: 2 }}>
          <FormControl fullWidth size="small" disabled={tenants.length === 0}>
            <InputLabel>Tenant</InputLabel>
            <Select
              label="Tenant"
              value={tenantId}
              onChange={(e) => onTenantChange(e.target.value)}
            >
              <MenuItem value="">All Tenants</MenuItem>
              {tenants.map((t) => (
                <MenuItem key={t.id} value={t.id}>
                  {t.name}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
        </Grid>

        <Grid size={{ xs: 12, sm: 4, md: 2 }}>
          <FormControl fullWidth size="small">
            <InputLabel>Project</InputLabel>
            <Select
              label="Project"
              value={projectId}
              onChange={(e) => onProjectChange(e.target.value)}
            >
              <MenuItem value="">All Projects</MenuItem>
              {projects.map((p) => (
                <MenuItem key={p.id} value={p.id}>
                  {p.name}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
        </Grid>

        <Grid size={{ xs: 12, md: 2 }}>
          <Box sx={{ display: 'flex', justifyContent: { xs: 'flex-start', md: 'flex-end' }, gap: 1 }}>
            <ToggleButtonGroup
              size="small"
              exclusive
              value={viewMode}
              onChange={(_e, next) => next && onViewModeChange(next)}
              aria-label="Template view mode"
            >
              <ToggleButton value="grid" aria-label="Grid view">
                <Tooltip title="Grid view">
                  <GridViewIcon fontSize="small" />
                </Tooltip>
              </ToggleButton>
              <ToggleButton value="table" aria-label="Table view">
                <Tooltip title="Table view">
                  <TableViewIcon fontSize="small" />
                </Tooltip>
              </ToggleButton>
            </ToggleButtonGroup>

            <Tooltip title="Refresh templates">
              <span>
                <IconButton onClick={onRefresh} disabled={refreshing} aria-label="Refresh">
                  <RefreshIcon fontSize="small" />
                </IconButton>
              </span>
            </Tooltip>
          </Box>
        </Grid>

        <Grid size={{ xs: 12, sm: 4, md: 2 }}>
          <FormControl fullWidth size="small">
            <InputLabel>Protocol</InputLabel>
            <Select
              label="Protocol"
              value={protocol}
              onChange={(e) => onProtocolChange(e.target.value as ConnectivityProtocol | '')}
            >
              <MenuItem value="">All Protocols</MenuItem>
              {CONNECTIVITY_PROTOCOL_OPTIONS.map((p) => (
                <MenuItem key={p.value} value={p.value}>
                  {p.label}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
        </Grid>

        <Grid size={{ xs: 12, sm: 4, md: 2 }}>
          <FormControl fullWidth size="small">
            <InputLabel>Status</InputLabel>
            <Select
              label="Status"
              value={status}
              onChange={(e) => onStatusChange(e.target.value as TemplateStatus | '')}
            >
              <MenuItem value="">All Statuses</MenuItem>
              <MenuItem value="ACTIVE">Active</MenuItem>
              <MenuItem value="INACTIVE">Inactive</MenuItem>
              <MenuItem value="DEPRECATED">Deprecated</MenuItem>
              <MenuItem value="ARCHIVED">Archived</MenuItem>
            </Select>
          </FormControl>
        </Grid>

        <Grid size={{ xs: 12, sm: 4, md: 2 }}>
          <FormControl fullWidth size="small">
            <InputLabel>Category</InputLabel>
            <Select
              label="Category"
              value={category}
              onChange={(e) => onCategoryChange(e.target.value as TemplateCategory | '')}
            >
              <MenuItem value="">All Categories</MenuItem>
              {TEMPLATE_CATEGORY_OPTIONS.map((c) => (
                <MenuItem key={c.value} value={c.value}>
                  {c.label}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
        </Grid>
      </Grid>
    </Paper>
  );
};
