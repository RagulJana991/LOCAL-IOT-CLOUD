import { useEffect, useState, type FC } from 'react';
import { useNavigate, useParams } from 'react-router';
import { useSnackbar } from 'notistack';
import {
  Alert,
  Box,
  Button,
  FormControl,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  Skeleton,
  Stack,
  Tab,
  Tabs,
  Typography,
} from '@mui/material';
import {
  ArchiveOutlined as ArchiveIcon,
  ArrowBack as BackIcon,
  CompareArrows as CompareIcon,
  ContentCopy as DuplicateIcon,
  Publish as PublishIcon,
  SaveOutlined as SaveIcon,
} from '@mui/icons-material';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { useAuthStore } from '../features/auth/store/useAuthStore';
import {
  useArchiveDeviceTemplateMutation,
  useDeviceTemplateQuery,
  useDuplicateDeviceTemplateMutation,
  useTemplateHierarchyQuery,
} from '../features/device-templates/hooks/useDeviceTemplates';
import {
  useCreateTemplateVersionMutation,
  useDeprecateTemplateVersionMutation,
  usePublishTemplateVersionMutation,
  useTemplateVersionQuery,
  useUpdateTemplateVersionMutation,
} from '../features/device-templates/hooks/useTemplateVersions';
import {
  useAddTemplateSensorMutation,
  useDeleteTemplateSensorMutation,
  useUpdateTemplateSensorMutation,
} from '../features/device-templates/hooks/useTemplateSensors';
import { TemplateAccessDenied } from '../features/device-templates/components/TemplateAccessDenied';
import { TemplateOverview } from '../features/device-templates/components/TemplateOverview';
import { ProtocolConfigurationEditor } from '../features/device-templates/components/ProtocolConfigurationEditor';
import {
  TemplateSensorEditor,
  type EditableTemplateSensor,
} from '../features/device-templates/components/TemplateSensorEditor';
import { RegisterMappingEditor } from '../features/device-templates/components/RegisterMappingEditor';
import { CapabilityEditor } from '../features/device-templates/components/CapabilityEditor';
import { MetadataSchemaEditor } from '../features/device-templates/components/MetadataSchemaEditor';
import { TemplateVersionHistory } from '../features/device-templates/components/TemplateVersionHistory';
import { PublishTemplateDialog } from '../features/device-templates/components/PublishTemplateDialog';
import { DuplicateTemplateDialog } from '../features/device-templates/components/DuplicateTemplateDialog';
import { ArchiveTemplateDialog } from '../features/device-templates/components/ArchiveTemplateDialog';
import { TemplateStatusChip } from '../features/device-templates/components/TemplateStatusChip';
import type {
  DeviceTemplateDuplicatePayload,
  TemplateCapability,
  TemplateMetadataSchema,
  TemplateSensorCreatePayload,
  TemplateSensorUpdatePayload,
  TemplateVersionCreatePayload,
  TemplateVersionSummary,
} from '../features/device-templates/types';
import {
  canManageTemplates,
  canReadTemplates,
  extractApiErrorMessage,
  isForbiddenError,
  isIndustrialProtocol,
} from '../features/device-templates/utils/templateFormatting';

export const DeviceTemplateDetailsPage: FC = () => {
  const { templateId = '', versionId: routeVersionId = '' } = useParams();
  const navigate = useNavigate();
  const { enqueueSnackbar } = useSnackbar();
  const user = useAuthStore((state) => state.user);
  const canRead = canReadTemplates(user?.role);
  const canManage = canManageTemplates(user?.role);

  const [tab, setTab] = useState(0);
  const [selectedVersionId, setSelectedVersionId] = useState(routeVersionId);

  const [draftProtocolConfig, setDraftProtocolConfig] = useState<Record<string, unknown>>({});
  const [draftCapabilities, setDraftCapabilities] = useState<TemplateCapability[]>([]);
  const [draftMetadataSchema, setDraftMetadataSchema] = useState<TemplateMetadataSchema | null>(null);
  const [dirtyVersion, setDirtyVersion] = useState(false);

  const [publishTarget, setPublishTarget] = useState<TemplateVersionSummary | null>(null);
  const [publishError, setPublishError] = useState<string | null>(null);
  const [deprecateTarget, setDeprecateTarget] = useState<TemplateVersionSummary | null>(null);
  const [duplicateOpen, setDuplicateOpen] = useState(false);
  const [duplicateError, setDuplicateError] = useState<string | null>(null);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [archiveError, setArchiveError] = useState<string | null>(null);

  const hierarchyQuery = useTemplateHierarchyQuery(canRead);
  const templateQuery = useDeviceTemplateQuery(templateId, canRead);

  const versions = templateQuery.data?.versions ?? [];
  const effectiveVersionId =
    routeVersionId || selectedVersionId || templateQuery.data?.latest_version_id || '';

  const versionQuery = useTemplateVersionQuery(effectiveVersionId, canRead && Boolean(effectiveVersionId));

  const createVersionMutation = useCreateTemplateVersionMutation();
  const updateVersionMutation = useUpdateTemplateVersionMutation();
  const publishVersionMutation = usePublishTemplateVersionMutation();
  const deprecateVersionMutation = useDeprecateTemplateVersionMutation();
  const duplicateMutation = useDuplicateDeviceTemplateMutation();
  const archiveMutation = useArchiveDeviceTemplateMutation();
  const addSensorMutation = useAddTemplateSensorMutation();
  const updateSensorMutation = useUpdateTemplateSensorMutation();
  const deleteSensorMutation = useDeleteTemplateSensorMutation();

  useEffect(() => {
    if (routeVersionId) {
      setSelectedVersionId(routeVersionId);
    } else if (templateQuery.data?.latest_version_id && !selectedVersionId) {
      setSelectedVersionId(templateQuery.data.latest_version_id);
    }
  }, [routeVersionId, templateQuery.data?.latest_version_id, selectedVersionId]);

  useEffect(() => {
    if (versionQuery.data) {
      setDraftProtocolConfig(versionQuery.data.protocol_config ?? {});
      setDraftCapabilities(versionQuery.data.capabilities ?? []);
      setDraftMetadataSchema(versionQuery.data.metadata_schema ?? null);
      setDirtyVersion(false);
    }
  }, [versionQuery.data]);

  if (!canRead || isForbiddenError(templateQuery.error)) {
    return (
      <TemplateAccessDenied
        title="Device Template Access Denied"
        description="Your account does not have permission to view this device template."
      />
    );
  }

  if (templateQuery.isLoading) {
    return (
      <Stack spacing={2}>
        <Skeleton variant="rounded" height={80} />
        <Skeleton variant="rounded" height={380} />
      </Stack>
    );
  }

  if (templateQuery.isError || !templateQuery.data) {
    return (
      <Alert
        severity="error"
        action={
          <Button color="inherit" onClick={() => navigate('/device-templates')}>
            Back to Library
          </Button>
        }
      >
        {extractApiErrorMessage(templateQuery.error, 'Device template not found.')}
      </Alert>
    );
  }

  const template = templateQuery.data;
  const version = versionQuery.data ?? null;
  const isArchived = template.status === 'ARCHIVED';
  const isEditableDraft = canManage && !isArchived && version?.status === 'DRAFT';

  const editableSensors: EditableTemplateSensor[] = (version?.sensors ?? []).map((s) => ({
    id: s.id,
    localKey: s.id,
    code: s.code,
    name: s.name,
    sensor_type: s.sensor_type,
    unit: s.unit,
    data_type: s.data_type,
    min_value: s.min_value,
    max_value: s.max_value,
    default_value: s.default_value,
    sampling_interval: s.sampling_interval,
    calibration_scale: s.calibration_scale,
    calibration_offset: s.calibration_offset,
    register_mapping: s.register_mapping,
    is_required: s.is_required,
    display_order: s.display_order,
  }));

  const handleSelectVersion = (nextVersionId: string) => {
    setSelectedVersionId(nextVersionId);
    navigate(`/device-templates/${template.id}/versions/${nextVersionId}`);
  };

  const handleSaveVersionDraft = async () => {
    if (!version || !isEditableDraft) return;
    try {
      await updateVersionMutation.mutateAsync({
        versionId: version.id,
        payload: {
          protocol_config: draftProtocolConfig,
          capabilities: draftCapabilities,
          metadata_schema: draftMetadataSchema,
        },
      });
      setDirtyVersion(false);
      enqueueSnackbar('Draft version saved.', { variant: 'success' });
    } catch (err) {
      enqueueSnackbar(extractApiErrorMessage(err, 'Failed to save draft version.'), {
        variant: 'error',
      });
    }
  };

  const handleCreateVersion = async (payload: TemplateVersionCreatePayload) => {
    try {
      const created = await createVersionMutation.mutateAsync({
        templateId: template.id,
        payload,
      });
      enqueueSnackbar(`Draft version v${created.version_label} created.`, { variant: 'success' });
      handleSelectVersion(created.id);
    } catch (err) {
      throw new Error(extractApiErrorMessage(err, 'Failed to create version.'));
    }
  };

  const handlePublishConfirm = async (notes?: string) => {
    if (!publishTarget) return;
    setPublishError(null);
    try {
      await publishVersionMutation.mutateAsync({
        versionId: publishTarget.id,
        payload: { change_notes: notes },
      });
      enqueueSnackbar(`Version v${publishTarget.version_label} published.`, { variant: 'success' });
      setPublishTarget(null);
    } catch (err) {
      setPublishError(extractApiErrorMessage(err, 'Failed to publish version.'));
    }
  };

  const handleDeprecateConfirm = async () => {
    if (!deprecateTarget) return;
    try {
      await deprecateVersionMutation.mutateAsync({
        versionId: deprecateTarget.id,
        payload: { reason: 'Deprecated via Template Details UI' },
      });
      enqueueSnackbar(`Version v${deprecateTarget.version_label} deprecated.`, { variant: 'success' });
      setDeprecateTarget(null);
    } catch (err) {
      enqueueSnackbar(extractApiErrorMessage(err, 'Failed to deprecate version.'), {
        variant: 'error',
      });
    }
  };

  const handleDuplicateConfirm = async (payload: DeviceTemplateDuplicatePayload) => {
    setDuplicateError(null);
    try {
      const created = await duplicateMutation.mutateAsync({
        templateId: template.id,
        payload: { ...payload, source_version_id: version?.id },
      });
      enqueueSnackbar(`Duplicated as '${created.code}'.`, { variant: 'success' });
      setDuplicateOpen(false);
      navigate(`/device-templates/${created.id}`);
    } catch (err) {
      setDuplicateError(extractApiErrorMessage(err, 'Failed to duplicate template.'));
    }
  };

  const handleArchiveConfirm = async (reason?: string) => {
    setArchiveError(null);
    try {
      await archiveMutation.mutateAsync({
        templateId: template.id,
        payload: { reason },
      });
      enqueueSnackbar(`Template '${template.code}' archived.`, { variant: 'success' });
      setArchiveOpen(false);
    } catch (err) {
      setArchiveError(extractApiErrorMessage(err, 'Failed to archive template.'));
    }
  };

  const handleAddSensor = async (payload: TemplateSensorCreatePayload) => {
    if (!version) return;
    try {
      await addSensorMutation.mutateAsync({ versionId: version.id, payload });
      enqueueSnackbar(`Sensor '${payload.code}' added.`, { variant: 'success' });
    } catch (err) {
      throw new Error(extractApiErrorMessage(err, 'Failed to add sensor.'));
    }
  };

  const handleUpdateSensor = async (
    target: EditableTemplateSensor,
    payload: TemplateSensorUpdatePayload
  ) => {
    if (!version || !target.id) return;
    try {
      await updateSensorMutation.mutateAsync({
        sensorId: target.id,
        versionId: version.id,
        payload,
      });
      enqueueSnackbar(`Sensor '${payload.code ?? target.code}' updated.`, { variant: 'success' });
    } catch (err) {
      throw new Error(extractApiErrorMessage(err, 'Failed to update sensor.'));
    }
  };

  const handleRemoveSensor = async (target: EditableTemplateSensor) => {
    if (!version || !target.id) return;
    try {
      await deleteSensorMutation.mutateAsync({ sensorId: target.id, versionId: version.id });
      enqueueSnackbar(`Sensor '${target.code}' removed.`, { variant: 'success' });
    } catch (err) {
      enqueueSnackbar(extractApiErrorMessage(err, 'Failed to remove sensor.'), { variant: 'error' });
    }
  };

  return (
    <Box>
      <Stack
        direction={{ xs: 'column', md: 'row' }}
        spacing={2}
        sx={{
          justifyContent: 'space-between',
          alignItems: { xs: 'flex-start', md: 'center' },
          mb: 3,
        }}
      >
        <Box>
          <Button
            size="small"
            startIcon={<BackIcon />}
            onClick={() => navigate('/device-templates')}
            sx={{ mb: 1 }}
          >
            Back to Templates
          </Button>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', flexWrap: 'wrap' }}>
            <Typography variant="h4" sx={{ fontWeight: 700, fontSize: '26px' }}>
              {template.name}
            </Typography>
            <TemplateStatusChip status={template.status} />
            {version && <TemplateStatusChip status={version.status} />}
          </Stack>
          <Typography
            variant="caption"
            sx={{ fontFamily: '"IBM Plex Mono", monospace', color: 'text.secondary' }}
          >
            {template.code}
          </Typography>
        </Box>

        <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', alignItems: 'center' }}>
          {versions.length > 0 && (
            <FormControl size="small" sx={{ minWidth: 180 }}>
              <InputLabel>Version</InputLabel>
              <Select
                label="Version"
                value={effectiveVersionId}
                onChange={(e) => handleSelectVersion(e.target.value)}
              >
                {versions.map((v) => (
                  <MenuItem key={v.id} value={v.id}>
                    v{v.version_number} ({v.version_label}) · {v.status}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          )}
          {versions.length >= 2 && (
            <Button
              variant="outlined"
              startIcon={<CompareIcon />}
              onClick={() =>
                navigate(
                  `/device-templates/${template.id}/compare?source=${versions[1].id}&target=${versions[0].id}`
                )
              }
            >
              Compare
            </Button>
          )}
          {isEditableDraft && version && (
            <Button
              variant="contained"
              color="success"
              startIcon={<PublishIcon />}
              onClick={() => {
                setPublishError(null);
                setPublishTarget(version);
              }}
            >
              Publish
            </Button>
          )}
          {canManage && (
            <Button
              variant="outlined"
              startIcon={<DuplicateIcon />}
              onClick={() => {
                setDuplicateError(null);
                setDuplicateOpen(true);
              }}
            >
              Duplicate
            </Button>
          )}
          {canManage && !isArchived && (
            <Button
              variant="outlined"
              color="warning"
              startIcon={<ArchiveIcon />}
              onClick={() => {
                setArchiveError(null);
                setArchiveOpen(true);
              }}
            >
              Archive
            </Button>
          )}
        </Stack>
      </Stack>

      {version && version.status !== 'DRAFT' && (
        <Alert severity="info" sx={{ mb: 2.5 }}>
          Version <strong>v{version.version_label}</strong> is <strong>{version.status}</strong> and
          read-only. To make changes, create a new DRAFT version from the Version History tab.
        </Alert>
      )}

      {isArchived && (
        <Alert severity="warning" sx={{ mb: 2.5 }}>
          This template is <strong>ARCHIVED</strong>. Historical versions and assignments are
          preserved, but modifications and new bindings are disabled.
        </Alert>
      )}

      <Paper variant="outlined" sx={{ mb: 3 }}>
        <Tabs
          value={tab}
          onChange={(_e, next) => setTab(next)}
          variant="scrollable"
          scrollButtons="auto"
          sx={{ borderBottom: 1, borderColor: 'divider' }}
        >
          <Tab label="Overview" />
          <Tab label="Protocol Configuration" />
          <Tab label="Sensors" />
          <Tab label="Capabilities" />
          <Tab label="Metadata" />
          <Tab label="Version History" />
        </Tabs>

        <Box sx={{ p: { xs: 2, sm: 3 } }}>
          {tab === 0 && (
            <TemplateOverview
              template={template}
              version={version}
              projectName={hierarchyQuery.data?.projectNames[template.project_id]}
            />
          )}

          {tab === 1 && version && (
            <Stack spacing={2.5}>
              <ProtocolConfigurationEditor
                protocol={version.connectivity_protocol}
                gatewayTransportProtocol={version.gateway_transport_protocol}
                value={draftProtocolConfig}
                readOnly={!isEditableDraft}
                onChange={(next) => {
                  setDraftProtocolConfig(next);
                  setDirtyVersion(true);
                }}
              />
              {isEditableDraft && dirtyVersion && (
                <Box>
                  <Button
                    variant="contained"
                    startIcon={<SaveIcon />}
                    onClick={handleSaveVersionDraft}
                    disabled={updateVersionMutation.isPending}
                  >
                    Save Protocol Changes
                  </Button>
                </Box>
              )}
            </Stack>
          )}

          {tab === 2 && version && (
            <Stack spacing={4}>
              <TemplateSensorEditor
                protocol={version.connectivity_protocol}
                sensors={editableSensors}
                readOnly={!isEditableDraft}
                onAdd={handleAddSensor}
                onUpdate={handleUpdateSensor}
                onRemove={handleRemoveSensor}
                busy={
                  addSensorMutation.isPending ||
                  updateSensorMutation.isPending ||
                  deleteSensorMutation.isPending
                }
              />
              {isIndustrialProtocol(version.connectivity_protocol) && (
                <RegisterMappingEditor
                  protocol={version.connectivity_protocol}
                  sensors={editableSensors}
                  readOnly={!isEditableDraft}
                  onUpdateSensor={handleUpdateSensor}
                  busy={updateSensorMutation.isPending}
                />
              )}
            </Stack>
          )}

          {tab === 3 && version && (
            <Stack spacing={2}>
              <CapabilityEditor
                value={draftCapabilities}
                readOnly={!isEditableDraft}
                onChange={(next) => {
                  setDraftCapabilities(next);
                  setDirtyVersion(true);
                }}
              />
              {isEditableDraft && dirtyVersion && (
                <Box>
                  <Button
                    variant="contained"
                    startIcon={<SaveIcon />}
                    onClick={handleSaveVersionDraft}
                    disabled={updateVersionMutation.isPending}
                  >
                    Save Capabilities
                  </Button>
                </Box>
              )}
            </Stack>
          )}

          {tab === 4 && version && (
            <Stack spacing={2}>
              <MetadataSchemaEditor
                value={draftMetadataSchema}
                readOnly={!isEditableDraft}
                onChange={(next) => {
                  setDraftMetadataSchema(next);
                  setDirtyVersion(true);
                }}
              />
              {isEditableDraft && dirtyVersion && (
                <Box>
                  <Button
                    variant="contained"
                    startIcon={<SaveIcon />}
                    onClick={handleSaveVersionDraft}
                    disabled={updateVersionMutation.isPending}
                  >
                    Save Metadata Schema
                  </Button>
                </Box>
              )}
            </Stack>
          )}

          {tab === 5 && (
            <TemplateVersionHistory
              versions={versions}
              selectedVersionId={effectiveVersionId}
              templateArchived={isArchived}
              canManage={canManage}
              onSelectVersion={(vid) => {
                handleSelectVersion(vid);
                setTab(0);
              }}
              onCreateVersion={handleCreateVersion}
              onPublishVersion={(v) => {
                setPublishError(null);
                setPublishTarget(v);
              }}
              onDeprecateVersion={(v) => setDeprecateTarget(v)}
              onCompare={(srcId, tgtId) =>
                navigate(
                  `/device-templates/${template.id}/compare${
                    srcId && tgtId ? `?source=${srcId}&target=${tgtId}` : ''
                  }`
                )
              }
              busy={
                createVersionMutation.isPending ||
                publishVersionMutation.isPending ||
                deprecateVersionMutation.isPending
              }
            />
          )}
        </Box>
      </Paper>

      <PublishTemplateDialog
        open={Boolean(publishTarget)}
        templateName={template.name}
        versionLabel={publishTarget?.version_label}
        loading={publishVersionMutation.isPending}
        error={publishError}
        onCancel={() => setPublishTarget(null)}
        onConfirm={handlePublishConfirm}
      />

      <ConfirmDialog
        open={Boolean(deprecateTarget)}
        title="Deprecate Template Version"
        message={`Deprecate version v${deprecateTarget?.version_label ?? ''}? Existing device assignments will remain intact, and new assignments to this version will be blocked.`}
        confirmLabel="Deprecate"
        loading={deprecateVersionMutation.isPending}
        danger
        onCancel={() => setDeprecateTarget(null)}
        onConfirm={handleDeprecateConfirm}
      />

      <DuplicateTemplateDialog
        open={duplicateOpen}
        template={template}
        projects={hierarchyQuery.data?.projects ?? []}
        loading={duplicateMutation.isPending}
        error={duplicateError}
        onCancel={() => setDuplicateOpen(false)}
        onConfirm={handleDuplicateConfirm}
      />

      <ArchiveTemplateDialog
        open={archiveOpen}
        templateName={template.name}
        templateCode={template.code}
        loading={archiveMutation.isPending}
        error={archiveError}
        onCancel={() => setArchiveOpen(false)}
        onConfirm={handleArchiveConfirm}
      />
    </Box>
  );
};
