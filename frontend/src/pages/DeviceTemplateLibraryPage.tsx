import { useMemo, useState, type FC } from 'react';
import { useNavigate } from 'react-router';
import { useSnackbar } from 'notistack';
import {
  Alert,
  Box,
  Button,
  Grid,
  Pagination,
  Paper,
  Skeleton,
  Stack,
  Typography,
} from '@mui/material';
import {
  Add as AddIcon,
  LayersOutlined as LayersIcon,
  Refresh as RefreshIcon,
} from '@mui/icons-material';
import { PageHeader } from '../components/PageHeader';
import { useAuthStore } from '../features/auth/store/useAuthStore';
import {
  useArchiveDeviceTemplateMutation,
  useDeviceTemplateCountsQuery,
  useDeviceTemplatesQuery,
  useDuplicateDeviceTemplateMutation,
  useTemplateHierarchyQuery,
} from '../features/device-templates/hooks/useDeviceTemplates';
import { TemplateAccessDenied } from '../features/device-templates/components/TemplateAccessDenied';
import { TemplateFilters } from '../features/device-templates/components/TemplateFilters';
import { TemplateCard } from '../features/device-templates/components/TemplateCard';
import { TemplateTable } from '../features/device-templates/components/TemplateTable';
import { DuplicateTemplateDialog } from '../features/device-templates/components/DuplicateTemplateDialog';
import { ArchiveTemplateDialog } from '../features/device-templates/components/ArchiveTemplateDialog';
import type {
  ConnectivityProtocol,
  DeviceTemplateDuplicatePayload,
  DeviceTemplateSummary,
  TemplateCategory,
  TemplateStatus,
} from '../features/device-templates/types';
import {
  canManageTemplates,
  canReadTemplates,
  extractApiErrorMessage,
  isForbiddenError,
} from '../features/device-templates/utils/templateFormatting';

export const DeviceTemplateLibraryPage: FC = () => {
  const navigate = useNavigate();
  const { enqueueSnackbar } = useSnackbar();
  const user = useAuthStore((state) => state.user);
  const canRead = canReadTemplates(user?.role);
  const canManage = canManageTemplates(user?.role);

  const [search, setSearch] = useState('');
  const [orgId, setOrgId] = useState('');
  const [tenantId, setTenantId] = useState('');
  const [projectId, setProjectId] = useState('');
  const [status, setStatus] = useState<TemplateStatus | ''>('');
  const [protocol, setProtocol] = useState<ConnectivityProtocol | ''>('');
  const [category, setCategory] = useState<TemplateCategory | ''>('');
  const [viewMode, setViewMode] = useState<'grid' | 'table'>('grid');
  const [page, setPage] = useState(1);
  const pageSize = 12;

  const [duplicateTarget, setDuplicateTarget] = useState<DeviceTemplateSummary | null>(null);
  const [duplicateError, setDuplicateError] = useState<string | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<DeviceTemplateSummary | null>(null);
  const [archiveError, setArchiveError] = useState<string | null>(null);

  const hierarchyQuery = useTemplateHierarchyQuery(canRead);
  const countsQuery = useDeviceTemplateCountsQuery(projectId || undefined, canRead);
  const templatesQuery = useDeviceTemplatesQuery(
    {
      project_id: projectId || undefined,
      search: search || undefined,
      status,
      protocol,
      device_category: category,
      page,
      page_size: pageSize,
    },
    canRead
  );

  const duplicateMutation = useDuplicateDeviceTemplateMutation();
  const archiveMutation = useArchiveDeviceTemplateMutation();

  const organizations = useMemo(
    () => hierarchyQuery.data?.organizations ?? [],
    [hierarchyQuery.data?.organizations]
  );
  const allTenants = useMemo(
    () => hierarchyQuery.data?.tenants ?? [],
    [hierarchyQuery.data?.tenants]
  );
  const allProjects = useMemo(
    () => hierarchyQuery.data?.projects ?? [],
    [hierarchyQuery.data?.projects]
  );
  const projectNames = hierarchyQuery.data?.projectNames ?? {};

  const filteredTenants = useMemo(
    () => (orgId ? allTenants.filter((t) => t.organization_id === orgId) : allTenants),
    [allTenants, orgId]
  );
  const filteredProjects = useMemo(() => {
    if (tenantId) return allProjects.filter((p) => p.tenant_id === tenantId);
    if (orgId) return allProjects.filter((p) => p.organization_id === orgId);
    return allProjects;
  }, [allProjects, orgId, tenantId]);

  if (!canRead || isForbiddenError(templatesQuery.error)) {
    return (
      <TemplateAccessDenied
        title="Device Templates Access Denied"
        description="Your role does not have permission to access the Device Template Library."
      />
    );
  }

  const handleOpen = (tpl: DeviceTemplateSummary) => {
    navigate(`/device-templates/${tpl.id}`);
  };

  const handleDuplicateConfirm = async (payload: DeviceTemplateDuplicatePayload) => {
    if (!duplicateTarget) return;
    setDuplicateError(null);
    try {
      const created = await duplicateMutation.mutateAsync({
        templateId: duplicateTarget.id,
        payload,
      });
      enqueueSnackbar(`Template '${created.code}' created as a new draft.`, { variant: 'success' });
      setDuplicateTarget(null);
      navigate(`/device-templates/${created.id}`);
    } catch (err) {
      setDuplicateError(extractApiErrorMessage(err, 'Failed to duplicate template.'));
    }
  };

  const handleArchiveConfirm = async (reason?: string) => {
    if (!archiveTarget) return;
    setArchiveError(null);
    try {
      await archiveMutation.mutateAsync({
        templateId: archiveTarget.id,
        payload: { reason },
      });
      enqueueSnackbar(`Template '${archiveTarget.code}' archived.`, { variant: 'success' });
      setArchiveTarget(null);
    } catch (err) {
      setArchiveError(extractApiErrorMessage(err, 'Failed to archive template.'));
    }
  };

  const hasFilters = Boolean(search || projectId || status || protocol || category);
  const items = templatesQuery.data?.items ?? [];
  const total = templatesQuery.data?.total ?? 0;
  const totalPages = templatesQuery.data?.total_pages ?? 1;

  return (
    <Box>
      <PageHeader
        title="Device Templates"
        subtitle="Reusable, version-controlled equipment blueprints for industrial and IoT devices."
        action={
          canManage ? (
            <Button
              variant="contained"
              startIcon={<AddIcon />}
              onClick={() => navigate('/device-templates/new')}
              sx={{ textTransform: 'none', fontWeight: 600 }}
            >
              Create Template
            </Button>
          ) : undefined
        }
      />

      {/* Server-side KPI totals (fetched via page_size=1 count queries, never from current page) */}
      <Grid container spacing={2} sx={{ mb: 3 }}>
        {[
          { label: 'Total Templates', value: countsQuery.data?.total },
          { label: 'Active', value: countsQuery.data?.active },
          { label: 'Deprecated', value: countsQuery.data?.deprecated },
          { label: 'Archived', value: countsQuery.data?.archived },
        ].map((kpi) => (
          <Grid key={kpi.label} size={{ xs: 6, md: 3 }}>
            <Paper variant="outlined" sx={{ p: 2 }}>
              <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 600 }}>
                {kpi.label}
              </Typography>
              <Typography variant="h4" sx={{ fontWeight: 700, mt: 0.5 }}>
                {countsQuery.isLoading ? <Skeleton width={48} /> : kpi.value ?? '—'}
              </Typography>
            </Paper>
          </Grid>
        ))}
      </Grid>

      <TemplateFilters
        search={search}
        onSearchChange={(v) => {
          setSearch(v);
          setPage(1);
        }}
        orgId={orgId}
        onOrgChange={(v) => {
          setOrgId(v);
          setTenantId('');
          setProjectId('');
          setPage(1);
        }}
        organizations={organizations}
        tenantId={tenantId}
        onTenantChange={(v) => {
          setTenantId(v);
          setProjectId('');
          setPage(1);
        }}
        tenants={filteredTenants}
        projectId={projectId}
        onProjectChange={(v) => {
          setProjectId(v);
          setPage(1);
        }}
        projects={filteredProjects}
        status={status}
        onStatusChange={(v) => {
          setStatus(v);
          setPage(1);
        }}
        protocol={protocol}
        onProtocolChange={(v) => {
          setProtocol(v);
          setPage(1);
        }}
        category={category}
        onCategoryChange={(v) => {
          setCategory(v);
          setPage(1);
        }}
        viewMode={viewMode}
        onViewModeChange={setViewMode}
        onRefresh={() => {
          templatesQuery.refetch();
          countsQuery.refetch();
        }}
        refreshing={templatesQuery.isFetching}
      />

      {templatesQuery.isError && (
        <Alert
          severity="error"
          sx={{ mb: 3 }}
          action={
            <Button
              color="inherit"
              size="small"
              startIcon={<RefreshIcon />}
              onClick={() => templatesQuery.refetch()}
            >
              Retry
            </Button>
          }
        >
          {extractApiErrorMessage(templatesQuery.error, 'Failed to load device templates.')}
        </Alert>
      )}

      {templatesQuery.isLoading ? (
        <Grid container spacing={2.5}>
          {[0, 1, 2, 3].map((i) => (
            <Grid key={i} size={{ xs: 12, sm: 6, md: 4, lg: 3 }}>
              <Skeleton variant="rounded" height={230} />
            </Grid>
          ))}
        </Grid>
      ) : items.length === 0 ? (
        <Paper variant="outlined" sx={{ p: { xs: 4, sm: 6 }, textAlign: 'center' }}>
          <LayersIcon sx={{ fontSize: 56, opacity: 0.3, mb: 1.5 }} />
          <Typography variant="h6" sx={{ fontWeight: 700, mb: 0.5 }}>
            {hasFilters ? 'No matching templates found' : 'No device templates yet'}
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5, maxWidth: 460, mx: 'auto' }}>
            {hasFilters
              ? 'Try clearing one or more filters or broadening your search term.'
              : 'Create your first reusable industrial or IoT equipment blueprint with protocol defaults, sensors, and register mappings.'}
          </Typography>
          <Stack direction="row" spacing={1.5} sx={{ justifyContent: 'center' }}>
            {hasFilters && (
              <Button
                variant="outlined"
                onClick={() => {
                  setSearch('');
                  setOrgId('');
                  setTenantId('');
                  setProjectId('');
                  setStatus('');
                  setProtocol('');
                  setCategory('');
                  setPage(1);
                }}
              >
                Clear Filters
              </Button>
            )}
            {canManage && (
              <Button
                variant="contained"
                startIcon={<AddIcon />}
                onClick={() => navigate('/device-templates/new')}
              >
                Create Template
              </Button>
            )}
          </Stack>
        </Paper>
      ) : viewMode === 'grid' ? (
        <Grid container spacing={2.5}>
          {items.map((tpl) => (
            <Grid key={tpl.id} size={{ xs: 12, sm: 6, md: 4, lg: 3 }}>
              <TemplateCard
                template={tpl}
                projectName={projectNames[tpl.project_id]}
                canManage={canManage}
                onOpen={handleOpen}
                onDuplicate={(t) => {
                  setDuplicateError(null);
                  setDuplicateTarget(t);
                }}
                onArchive={(t) => {
                  setArchiveError(null);
                  setArchiveTarget(t);
                }}
              />
            </Grid>
          ))}
        </Grid>
      ) : (
        <TemplateTable
          templates={items}
          projectNames={projectNames}
          canManage={canManage}
          onOpen={handleOpen}
          onDuplicate={(t) => {
            setDuplicateError(null);
            setDuplicateTarget(t);
          }}
          onArchive={(t) => {
            setArchiveError(null);
            setArchiveTarget(t);
          }}
        />
      )}

      {total > 0 && (
        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          spacing={1.5}
          sx={{ justifyContent: 'space-between', alignItems: 'center', mt: 3 }}
        >
          <Typography variant="caption" color="text.secondary">
            Showing {items.length} of {total} template(s) (Page {page} of {totalPages})
          </Typography>
          <Pagination
            count={totalPages}
            page={page}
            onChange={(_e, next) => setPage(next)}
            color="primary"
            size="small"
          />
        </Stack>
      )}

      <DuplicateTemplateDialog
        open={Boolean(duplicateTarget)}
        template={duplicateTarget}
        projects={allProjects}
        loading={duplicateMutation.isPending}
        error={duplicateError}
        onCancel={() => setDuplicateTarget(null)}
        onConfirm={handleDuplicateConfirm}
      />

      <ArchiveTemplateDialog
        open={Boolean(archiveTarget)}
        templateName={archiveTarget?.name}
        templateCode={archiveTarget?.code}
        loading={archiveMutation.isPending}
        error={archiveError}
        onCancel={() => setArchiveTarget(null)}
        onConfirm={handleArchiveConfirm}
      />
    </Box>
  );
};
