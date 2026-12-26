import { useMemo, useState, type FC } from 'react';
import { useNavigate } from 'react-router';
import {
  Box,
  Button,
  FormControl,
  Grid,
  InputAdornment,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import {
  Key as KeyIcon,
  Refresh as RefreshIcon,
  Search as SearchIcon,
} from '@mui/icons-material';
import { PageHeader } from '../components/PageHeader';
import { useAuthStore } from '../features/auth/store/useAuthStore';
import {
  useDeviceEnrollmentsQuery,
  useEnrollmentHierarchyQuery,
} from '../features/enrollment/hooks/useEnrollment';
import { EnrollmentAccessDenied } from '../features/enrollment/components/EnrollmentAccessDenied';
import { EnrollmentHistoryTable } from '../features/enrollment/components/EnrollmentHistoryTable';
import {
  extractApiErrorMessage,
  isEnrollmentAdmin,
  isForbiddenError,
} from '../features/enrollment/utils/enrollmentUtils';

const EMPTY_PROJECTS_MAP: Record<string, import('../features/enrollment/types').ResolvedProjectInfo> = {};
const EMPTY_GATEWAYS_MAP: Record<string, import('../features/enrollment/types').ResolvedGatewayInfo> = {};
const EMPTY_RECORDS: import('../features/enrollment/types').DeviceEnrollmentRecord[] = [];

const ENROLLMENT_STATUS_OPTIONS = [
  'PENDING',
  'PROVISIONING',
  'PROVISIONED',
  'ACTIVE',
  'FAILED',
  'SUSPENDED',
  'REVOKED',
];

export const EnrollmentHistory: FC = () => {
  const navigate = useNavigate();
  const user = useAuthStore((state) => state.user);
  const canManage = isEnrollmentAdmin(user?.role);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [projectFilter, setProjectFilter] = useState('');
  const [gatewayFilter, setGatewayFilter] = useState('');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const enrollmentsQuery = useDeviceEnrollmentsQuery(
    {
      project_id: projectFilter || undefined,
      gateway_id: gatewayFilter || undefined,
      status: statusFilter || undefined,
    },
    canManage
  );

  const hierarchyQuery = useEnrollmentHierarchyQuery(canManage);

  const projectsById = hierarchyQuery.data?.projectsById ?? EMPTY_PROJECTS_MAP;
  const gatewaysById = hierarchyQuery.data?.gatewaysById ?? EMPTY_GATEWAYS_MAP;
  const availableProjects = hierarchyQuery.data?.projects ?? [];
  const availableGateways = useMemo(() => {
    const all = hierarchyQuery.data?.gateways ?? [];
    if (!projectFilter) return all;
    return all.filter((g) => g.project_id === projectFilter);
  }, [hierarchyQuery.data?.gateways, projectFilter]);

  const allRecords = enrollmentsQuery.data ?? EMPTY_RECORDS;

  const filteredRecords = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return allRecords;

    return allRecords.filter((record) => {
      const project = projectsById[record.project_id];
      const gateway = gatewaysById[record.gateway_id];
      const haystack = [
        record.device_name,
        record.external_device_id,
        record.device_id,
        record.model,
        record.firmware_version,
        record.connectivity_protocol,
        record.source_ip,
        record.status,
        record.project_id,
        record.gateway_id,
        project?.name,
        project?.code,
        gateway?.name,
        gateway?.code,
        ...record.capabilities,
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();

      return haystack.includes(query);
    });
  }, [allRecords, search, projectsById, gatewaysById]);

  const totalPages = Math.max(1, Math.ceil(filteredRecords.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const pagedRecords = useMemo(() => {
    const start = (safePage - 1) * pageSize;
    return filteredRecords.slice(start, start + pageSize);
  }, [filteredRecords, safePage, pageSize]);

  const stats = useMemo(() => {
    let pending = 0;
    let provisionedOrActive = 0;
    let failedOrRevoked = 0;
    for (const r of allRecords) {
      if (r.status === 'PENDING' || r.status === 'PROVISIONING') pending += 1;
      else if (r.status === 'PROVISIONED' || r.status === 'ACTIVE') provisionedOrActive += 1;
      else failedOrRevoked += 1;
    }
    return {
      total: allRecords.length,
      pending,
      provisionedOrActive,
      failedOrRevoked,
    };
  }, [allRecords]);

  const hasActiveFilters = Boolean(
    search.trim() || statusFilter || projectFilter || gatewayFilter
  );

  const handleClearFilters = () => {
    setSearch('');
    setStatusFilter('');
    setProjectFilter('');
    setGatewayFilter('');
    setPage(1);
  };

  if (!canManage || isForbiddenError(enrollmentsQuery.error)) {
    return (
      <Box>
        <PageHeader
          title="Enrollment History"
          subtitle="Audit device registration attempts and enrollment lifecycle states."
        />
        <EnrollmentAccessDenied />
      </Box>
    );
  }

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
      <PageHeader
        title="Enrollment History"
        subtitle="Inspect device registration records, connectivity protocols, attempt counts, and authorized source IPs."
      >
        <Button
          variant="outlined"
          startIcon={<KeyIcon />}
          onClick={() => navigate('/enrollment/tokens')}
        >
          Enrollment Tokens
        </Button>
      </PageHeader>

      {/* Summary KPI Cards */}
      <Grid container spacing={2}>
        {[
          { label: 'Total Enrollments', value: stats.total, color: 'text.primary' },
          { label: 'Pending / Provisioning', value: stats.pending, color: 'warning.main' },
          {
            label: 'Provisioned / Active',
            value: stats.provisionedOrActive,
            color: 'success.main',
          },
          {
            label: 'Failed / Suspended / Revoked',
            value: stats.failedOrRevoked,
            color: 'error.main',
          },
        ].map((card) => (
          <Grid key={card.label} size={{ xs: 6, md: 3 }}>
            <Paper sx={{ p: 2.25 }}>
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.04em' }}
              >
                {card.label}
              </Typography>
              <Typography
                variant="h4"
                sx={{
                  mt: 0.75,
                  fontWeight: 700,
                  color: card.color,
                  fontVariantNumeric: 'tabular-nums',
                }}
              >
                {enrollmentsQuery.isLoading ? '—' : card.value.toLocaleString()}
              </Typography>
            </Paper>
          </Grid>
        ))}
      </Grid>

      {/* Filter Bar */}
      <Paper sx={{ p: 2.25 }}>
        <Grid container spacing={2} sx={{ alignItems: 'center' }}>
          <Grid size={{ xs: 12, md: 4 }}>
            <TextField
              fullWidth
              size="small"
              placeholder="Search device name, external ID, IP, or protocol…"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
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
              <InputLabel id="enroll-status-filter-label">Status</InputLabel>
              <Select
                labelId="enroll-status-filter-label"
                label="Status"
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
              >
                <MenuItem value="">All statuses</MenuItem>
                {ENROLLMENT_STATUS_OPTIONS.map((status) => (
                  <MenuItem key={status} value={status}>
                    {status.charAt(0) + status.slice(1).toLowerCase()}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          <Grid size={{ xs: 12, sm: 4, md: 3 }}>
            <FormControl fullWidth size="small">
              <InputLabel id="enroll-project-filter-label">Project</InputLabel>
              <Select
                labelId="enroll-project-filter-label"
                label="Project"
                value={projectFilter}
                onChange={(e) => {
                  setProjectFilter(e.target.value);
                  setGatewayFilter('');
                  setPage(1);
                }}
              >
                <MenuItem value="">All projects</MenuItem>
                {availableProjects.map((project) => (
                  <MenuItem key={project.id} value={project.id}>
                    {project.name}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          <Grid size={{ xs: 12, sm: 4, md: 3 }}>
            <FormControl fullWidth size="small">
              <InputLabel id="enroll-gateway-filter-label">Gateway</InputLabel>
              <Select
                labelId="enroll-gateway-filter-label"
                label="Gateway"
                value={gatewayFilter}
                onChange={(e) => {
                  setGatewayFilter(e.target.value);
                  setPage(1);
                }}
              >
                <MenuItem value="">All gateways</MenuItem>
                {availableGateways.map((gateway) => (
                  <MenuItem key={gateway.id} value={gateway.id}>
                    {gateway.name}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          <Grid size={{ xs: 12 }}>
            <Stack direction="row" spacing={1} sx={{ justifyContent: 'flex-end' }}>
              {hasActiveFilters && (
                <Button size="small" color="inherit" onClick={handleClearFilters}>
                  Clear filters
                </Button>
              )}
              <Button
                size="small"
                variant="outlined"
                startIcon={<RefreshIcon />}
                onClick={() => {
                  enrollmentsQuery.refetch();
                  hierarchyQuery.refetch();
                }}
                disabled={enrollmentsQuery.isFetching}
              >
                Refresh
              </Button>
            </Stack>
          </Grid>
        </Grid>
      </Paper>

      <EnrollmentHistoryTable
        records={pagedRecords}
        projectsById={projectsById}
        gatewaysById={gatewaysById}
        loading={enrollmentsQuery.isLoading}
        errorMessage={
          enrollmentsQuery.isError
            ? extractApiErrorMessage(enrollmentsQuery.error, 'Failed to load enrollment history.')
            : null
        }
        page={safePage}
        pageSize={pageSize}
        total={filteredRecords.length}
        onPageChange={setPage}
        onPageSizeChange={(nextSize) => {
          setPageSize(nextSize);
          setPage(1);
        }}
        onRetry={() => enrollmentsQuery.refetch()}
        hasActiveFilters={hasActiveFilters}
      />
    </Box>
  );
};
