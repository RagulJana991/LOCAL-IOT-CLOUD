import { useEffect, useMemo, useState, type FC } from 'react';
import { useNavigate } from 'react-router';
import { useSnackbar } from 'notistack';
import {
  Box,
  Button,
  Checkbox,
  FormControl,
  FormControlLabel,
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
  Add as AddIcon,
  History as HistoryIcon,
  Refresh as RefreshIcon,
  Search as SearchIcon,
} from '@mui/icons-material';
import { PageHeader } from '../components/PageHeader';
import { useAuthStore } from '../features/auth/store/useAuthStore';
import {
  useCreateEnrollmentTokenMutation,
  useEnrollmentHierarchyQuery,
  useEnrollmentTokensQuery,
  useRevokeEnrollmentTokenMutation,
} from '../features/enrollment/hooks/useEnrollment';
import { EnrollmentAccessDenied } from '../features/enrollment/components/EnrollmentAccessDenied';
import { EnrollmentTokenTable } from '../features/enrollment/components/EnrollmentTokenTable';
import {
  GenerateTokenDialog,
  type GenerateTokenSubmitMeta,
} from '../features/enrollment/components/GenerateTokenDialog';
import { TokenSecretDialog } from '../features/enrollment/components/TokenSecretDialog';
import { RevokeTokenDialog } from '../features/enrollment/components/RevokeTokenDialog';
import type {
  EnrollmentToken,
  EnrollmentTokenCreatePayload,
  EnrollmentTokenCreated,
  ResolvedGatewayInfo,
  ResolvedProjectInfo,
} from '../features/enrollment/types';
import {
  extractApiErrorMessage,
  isEnrollmentAdmin,
  isForbiddenError,
} from '../features/enrollment/utils/enrollmentUtils';

const EMPTY_PROJECTS_MAP: Record<string, ResolvedProjectInfo> = {};
const EMPTY_GATEWAYS_MAP: Record<string, ResolvedGatewayInfo> = {};
const EMPTY_TOKENS: EnrollmentToken[] = [];

interface CreatedTokenOverlay {
  token: EnrollmentTokenCreated;
  projectLabel?: string;
  gatewayLabel?: string;
}

export const EnrollmentTokens: FC = () => {
  const navigate = useNavigate();
  const { enqueueSnackbar } = useSnackbar();
  const user = useAuthStore((state) => state.user);
  const canManage = isEnrollmentAdmin(user?.role);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [projectFilter, setProjectFilter] = useState('');
  const [gatewayFilter, setGatewayFilter] = useState('');
  const [includeRevoked, setIncludeRevoked] = useState(true);
  const [includeExpired, setIncludeExpired] = useState(true);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);

  const [generateOpen, setGenerateOpen] = useState(false);
  const [generateError, setGenerateError] = useState<string | null>(null);
  const [createdOverlay, setCreatedOverlay] = useState<CreatedTokenOverlay | null>(null);

  const [revokeTarget, setRevokeTarget] = useState<EnrollmentToken | null>(null);
  const [revokeError, setRevokeError] = useState<string | null>(null);

  // Ensure any ephemeral one-time secret is cleared from component memory on unmount.
  useEffect(() => {
    return () => {
      setCreatedOverlay(null);
    };
  }, []);

  const tokensQuery = useEnrollmentTokensQuery(
    {
      project_id: projectFilter || undefined,
      gateway_id: gatewayFilter || undefined,
      include_revoked: includeRevoked,
      include_expired: includeExpired,
    },
    canManage
  );

  const hierarchyQuery = useEnrollmentHierarchyQuery(canManage);
  const createMutation = useCreateEnrollmentTokenMutation();
  const revokeMutation = useRevokeEnrollmentTokenMutation();

  const projectsById = hierarchyQuery.data?.projectsById ?? EMPTY_PROJECTS_MAP;
  const gatewaysById = hierarchyQuery.data?.gatewaysById ?? EMPTY_GATEWAYS_MAP;
  const availableProjects = hierarchyQuery.data?.projects ?? [];
  const availableGateways = useMemo(() => {
    const all = hierarchyQuery.data?.gateways ?? [];
    if (!projectFilter) return all;
    return all.filter((g) => g.project_id === projectFilter);
  }, [hierarchyQuery.data?.gateways, projectFilter]);

  const allTokens = tokensQuery.data ?? EMPTY_TOKENS;

  const filteredTokens = useMemo(() => {
    const query = search.trim().toLowerCase();
    return allTokens.filter((token) => {
      if (statusFilter && token.status !== statusFilter) {
        return false;
      }
      if (!query) return true;

      const project = projectsById[token.project_id];
      const gateway = gatewaysById[token.gateway_id];
      const haystack = [
        token.name,
        token.token_id,
        token.id,
        token.project_id,
        token.gateway_id,
        project?.name,
        project?.code,
        gateway?.name,
        gateway?.code,
        gateway?.protocol,
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();

      return haystack.includes(query);
    });
  }, [allTokens, search, statusFilter, projectsById, gatewaysById]);

  const totalPages = Math.max(1, Math.ceil(filteredTokens.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const pagedTokens = useMemo(() => {
    const start = (safePage - 1) * pageSize;
    return filteredTokens.slice(start, start + pageSize);
  }, [filteredTokens, safePage, pageSize]);

  const stats = useMemo(() => {
    let active = 0;
    let exhausted = 0;
    let expiredOrRevoked = 0;
    for (const t of allTokens) {
      if (t.status === 'ACTIVE') active += 1;
      else if (t.status === 'EXHAUSTED') exhausted += 1;
      else expiredOrRevoked += 1;
    }
    return { total: allTokens.length, active, exhausted, expiredOrRevoked };
  }, [allTokens]);

  const hasActiveFilters = Boolean(
    search.trim() ||
      statusFilter ||
      projectFilter ||
      gatewayFilter ||
      !includeRevoked ||
      !includeExpired
  );

  const handleClearFilters = () => {
    setSearch('');
    setStatusFilter('');
    setProjectFilter('');
    setGatewayFilter('');
    setIncludeRevoked(true);
    setIncludeExpired(true);
    setPage(1);
  };

  const handleGenerateSubmit = async (
    payload: EnrollmentTokenCreatePayload,
    meta: GenerateTokenSubmitMeta
  ) => {
    setGenerateError(null);
    try {
      const created = await createMutation.mutateAsync(payload);
      // Immediately move the one-time secret to ephemeral React state and wipe mutation cache.
      setCreatedOverlay({
        token: created,
        projectLabel: meta.projectLabel ?? projectsById[created.project_id]?.name,
        gatewayLabel: meta.gatewayLabel ?? gatewaysById[created.gateway_id]?.name,
      });
      createMutation.reset();
      setGenerateOpen(false);
      enqueueSnackbar('Enrollment token created. Copy the secret now.', {
        variant: 'success',
      });
    } catch (error) {
      setGenerateError(
        extractApiErrorMessage(error, 'Failed to generate enrollment token.')
      );
    }
  };

  const handleConfirmRevoke = async () => {
    if (!revokeTarget) return;
    setRevokeError(null);
    try {
      await revokeMutation.mutateAsync(revokeTarget.id);
      enqueueSnackbar(`Revoked enrollment token "${revokeTarget.name}".`, {
        variant: 'success',
      });
      setRevokeTarget(null);
    } catch (error) {
      setRevokeError(
        extractApiErrorMessage(error, 'Failed to revoke enrollment token.')
      );
    }
  };

  if (!canManage || isForbiddenError(tokensQuery.error)) {
    return (
      <Box>
        <PageHeader
          title="Enrollment Tokens"
          subtitle="Issue and manage scoped device enrollment tokens."
        />
        <EnrollmentAccessDenied />
      </Box>
    );
  }

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
      <PageHeader
        title="Enrollment Tokens"
        subtitle="Issue, inspect, and revoke scoped bearer tokens used by devices to enroll with authorized gateways."
      >
        <Stack direction="row" spacing={1.5} useFlexGap sx={{ flexWrap: 'wrap' }}>
          <Button
            variant="outlined"
            startIcon={<HistoryIcon />}
            onClick={() => navigate('/enrollment/history')}
          >
            Enrollment History
          </Button>
          <Button
            variant="contained"
            startIcon={<AddIcon />}
            onClick={() => {
              setGenerateError(null);
              setGenerateOpen(true);
            }}
          >
            Generate Token
          </Button>
        </Stack>
      </PageHeader>

      {/* Summary KPI Cards */}
      <Grid container spacing={2}>
        {[
          { label: 'Total Tokens', value: stats.total, color: 'text.primary' },
          { label: 'Active', value: stats.active, color: 'success.main' },
          { label: 'Exhausted', value: stats.exhausted, color: 'info.main' },
          {
            label: 'Expired / Revoked',
            value: stats.expiredOrRevoked,
            color: 'warning.main',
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
                {tokensQuery.isLoading ? '—' : card.value.toLocaleString()}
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
              placeholder="Search name, token ID, project, or gateway…"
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
              <InputLabel id="token-status-filter-label">Status</InputLabel>
              <Select
                labelId="token-status-filter-label"
                label="Status"
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setPage(1);
                }}
              >
                <MenuItem value="">All statuses</MenuItem>
                <MenuItem value="ACTIVE">Active</MenuItem>
                <MenuItem value="EXHAUSTED">Exhausted</MenuItem>
                <MenuItem value="EXPIRED">Expired</MenuItem>
                <MenuItem value="REVOKED">Revoked</MenuItem>
              </Select>
            </FormControl>
          </Grid>

          <Grid size={{ xs: 12, sm: 4, md: 3 }}>
            <FormControl fullWidth size="small">
              <InputLabel id="token-project-filter-label">Project</InputLabel>
              <Select
                labelId="token-project-filter-label"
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
              <InputLabel id="token-gateway-filter-label">Gateway</InputLabel>
              <Select
                labelId="token-gateway-filter-label"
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
            <Stack
              direction={{ xs: 'column', sm: 'row' }}
              spacing={1.5}
              sx={{
                alignItems: { xs: 'flex-start', sm: 'center' },
                justifyContent: 'space-between',
              }}
            >
              <Stack direction="row" spacing={2} useFlexGap sx={{ flexWrap: 'wrap' }}>
                <FormControlLabel
                  control={
                    <Checkbox
                      size="small"
                      checked={includeRevoked}
                      onChange={(e) => {
                        setIncludeRevoked(e.target.checked);
                        setPage(1);
                      }}
                    />
                  }
                  label={<Typography variant="body2">Include revoked</Typography>}
                />
                <FormControlLabel
                  control={
                    <Checkbox
                      size="small"
                      checked={includeExpired}
                      onChange={(e) => {
                        setIncludeExpired(e.target.checked);
                        setPage(1);
                      }}
                    />
                  }
                  label={<Typography variant="body2">Include expired</Typography>}
                />
              </Stack>

              <Stack direction="row" spacing={1}>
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
                    tokensQuery.refetch();
                    hierarchyQuery.refetch();
                  }}
                  disabled={tokensQuery.isFetching}
                >
                  Refresh
                </Button>
              </Stack>
            </Stack>
          </Grid>
        </Grid>
      </Paper>

      <EnrollmentTokenTable
        tokens={pagedTokens}
        projectsById={projectsById}
        gatewaysById={gatewaysById}
        loading={tokensQuery.isLoading}
        errorMessage={
          tokensQuery.isError
            ? extractApiErrorMessage(tokensQuery.error, 'Failed to load enrollment tokens.')
            : null
        }
        page={safePage}
        pageSize={pageSize}
        total={filteredTokens.length}
        onPageChange={setPage}
        onPageSizeChange={(nextSize) => {
          setPageSize(nextSize);
          setPage(1);
        }}
        onRevokeClick={(token) => {
          setRevokeError(null);
          setRevokeTarget(token);
        }}
        onRetry={() => tokensQuery.refetch()}
        hasActiveFilters={hasActiveFilters}
      />

      <GenerateTokenDialog
        open={generateOpen}
        submitting={createMutation.isPending}
        errorMessage={generateError}
        onClose={() => {
          setGenerateError(null);
          setGenerateOpen(false);
        }}
        onSubmit={handleGenerateSubmit}
      />

      <TokenSecretDialog
        createdToken={createdOverlay?.token ?? null}
        projectLabel={createdOverlay?.projectLabel}
        gatewayLabel={createdOverlay?.gatewayLabel}
        onClose={() => setCreatedOverlay(null)}
      />

      <RevokeTokenDialog
        token={revokeTarget}
        projectLabel={revokeTarget ? projectsById[revokeTarget.project_id]?.name : undefined}
        gatewayLabel={revokeTarget ? gatewaysById[revokeTarget.gateway_id]?.name : undefined}
        loading={revokeMutation.isPending}
        errorMessage={revokeError}
        onConfirm={handleConfirmRevoke}
        onCancel={() => {
          setRevokeError(null);
          setRevokeTarget(null);
        }}
      />
    </Box>
  );
};
