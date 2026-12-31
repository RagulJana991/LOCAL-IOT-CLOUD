import { useState, type FC } from 'react';
import { useNavigate } from 'react-router';
import {
  Alert,
  Box,
  Button,
  Paper,
  Skeleton,
  Stack,
  Typography,
} from '@mui/material';
import {
  LayersOutlined as LayersIcon,
  OpenInNew as OpenIcon,
  Restore as RestoreIcon,
  SystemUpdateAlt as UpgradeIcon,
  Update as CheckUpdateIcon,
} from '@mui/icons-material';
import { useAuthStore } from '../../auth/store/useAuthStore';
import {
  useDeviceTemplateConfigurationQuery,
  useDeviceTemplateHistoryQuery,
  useDeviceTemplateSnapshotsQuery,
  useDeviceTemplateUpdatesQuery,
} from '../hooks/useTemplateAssignments';
import {
  canManageTemplates,
  canReadTemplates,
  formatDateTime,
} from '../utils/templateFormatting';
import { TemplateStatusChip } from './TemplateStatusChip';
import { TemplateApplicationStatus } from './TemplateApplicationStatus';
import { InheritedSensorTable } from './InheritedSensorTable';
import { AssignTemplateDialog } from './AssignTemplateDialog';
import { TemplateUpgradeDialog } from './TemplateUpgradeDialog';
import { TemplateRollbackDialog } from './TemplateRollbackDialog';
import { TemplateConfigurationHistory } from './TemplateConfigurationHistory';

interface DeviceTemplateTabProps {
  deviceId: string;
  deviceCode: string;
  deviceProtocol: string;
  defaultHost?: string | null;
}

export const DeviceTemplateTab: FC<DeviceTemplateTabProps> = ({
  deviceId,
  deviceCode,
  deviceProtocol,
  defaultHost,
}) => {
  const navigate = useNavigate();
  const user = useAuthStore((state) => state.user);
  const canRead = canReadTemplates(user?.role);
  const canManage = canManageTemplates(user?.role);

  const [assignOpen, setAssignOpen] = useState(false);
  const [upgradeOpen, setUpgradeOpen] = useState(false);
  const [rollbackOpen, setRollbackOpen] = useState(false);
  const [rollbackSnapshotId, setRollbackSnapshotId] = useState<string | null>(null);

  const configQuery = useDeviceTemplateConfigurationQuery(deviceId, canRead);
  const historyQuery = useDeviceTemplateHistoryQuery(deviceId, 1, 20, canRead);
  const updatesQuery = useDeviceTemplateUpdatesQuery(deviceId, canRead);
  const snapshotsQuery = useDeviceTemplateSnapshotsQuery(deviceId, 1, 20, canRead);

  if (!canRead) {
    return (
      <Alert severity="warning">
        Your role does not have permission to view device template configuration.
      </Alert>
    );
  }

  if (configQuery.isLoading) {
    return <Skeleton variant="rounded" height={240} />;
  }

  if (configQuery.isError || !configQuery.data) {
    return (
      <Alert severity="error">
        Failed to load device template configuration.
      </Alert>
    );
  }

  const cfg = configQuery.data;
  const active = cfg.assignment;
  const updates = updatesQuery.data;
  const snapshots = snapshotsQuery.data?.items ?? [];
  const inactiveSensors = cfg.inactive_sensors ?? [];

  const openRollbackFor = (snapshotId?: string | null) => {
    setRollbackSnapshotId(snapshotId ?? null);
    setRollbackOpen(true);
  };

  return (
    <Stack spacing={3}>
      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        spacing={2}
        sx={{ justifyContent: 'space-between', alignItems: { sm: 'center' } }}
      >
        <Box>
          <Typography variant="h6" sx={{ fontWeight: 700 }}>
            Template &amp; Configuration Inheritance
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Manage template versions, upgrades, configuration snapshots, controlled rollback, and
            sensor provenance on PC1.
          </Typography>
        </Box>
        <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
          {active && (
            <Button
              variant="outlined"
              startIcon={<CheckUpdateIcon />}
              onClick={() => updatesQuery.refetch()}
              disabled={updatesQuery.isFetching}
            >
              {updatesQuery.isFetching ? 'Checking…' : 'Check for Updates'}
            </Button>
          )}
          {canManage && cfg.configuration_applied && (
            <Button
              variant={updates?.update_available ? 'contained' : 'outlined'}
              startIcon={<UpgradeIcon />}
              onClick={() => setUpgradeOpen(true)}
            >
              {updates?.update_available
                ? `Upgrade to v${updates.latest_version_label}`
                : 'Compare Versions'}
            </Button>
          )}
          {canManage && snapshots.length > 0 && (
            <Button
              variant="outlined"
              color="warning"
              startIcon={<RestoreIcon />}
              onClick={() => openRollbackFor(updates?.latest_snapshot_id)}
            >
              Rollback
            </Button>
          )}
          {canManage && (
            <Button
              variant={cfg.configuration_applied ? 'outlined' : 'contained'}
              startIcon={<LayersIcon />}
              onClick={() => setAssignOpen(true)}
            >
              {active ? 'Review / Apply Template' : 'Assign Template'}
            </Button>
          )}
        </Stack>
      </Stack>

      {updates?.update_available && (
        <Alert
          severity="info"
          action={
            canManage ? (
              <Button color="inherit" size="small" onClick={() => setUpgradeOpen(true)}>
                Preview Upgrade
              </Button>
            ) : undefined
          }
        >
          A newer published version (<strong>v{updates.latest_version_label}</strong>) is available
          for <strong>{updates.template_code}</strong> (currently on{' '}
          <strong>v{updates.current_version_label}</strong>).
        </Alert>
      )}

      <TemplateApplicationStatus
        hasAssignment={cfg.has_assignment}
        configurationApplied={cfg.configuration_applied}
        applicationStatus={cfg.application_status}
        runtimeSynchronized={cfg.runtime_synchronized}
        credentialsProvisioned={cfg.credentials_provisioned}
        deviceStatus={cfg.device_status}
        enrollmentStatus={cfg.enrollment_status}
      />

      {!active ? (
        <Paper variant="outlined" sx={{ p: 4, textAlign: 'center' }}>
          <LayersIcon sx={{ fontSize: 48, opacity: 0.3, mb: 1 }} />
          <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 0.5 }}>
            No template assigned yet
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            Assign a published template to preview and instantiate missing sensors, protocol
            defaults, and capabilities without modifying existing credentials or telemetry.
          </Typography>
          {canManage && (
            <Button variant="outlined" onClick={() => setAssignOpen(true)}>
              Assign Template
            </Button>
          )}
        </Paper>
      ) : (
        <Paper variant="outlined" sx={{ p: 2.5 }}>
          <Stack
            direction={{ xs: 'column', sm: 'row' }}
            spacing={2}
            sx={{ justifyContent: 'space-between', alignItems: { sm: 'center' } }}
          >
            <Box>
              <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexWrap: 'wrap' }}>
                <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>
                  {active.template_name}
                </Typography>
                <TemplateStatusChip status={active.version_status} />
              </Stack>
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
              >
                {active.template_code} · v{active.version_label} · Source: {active.assignment_source} · Applied: {formatDateTime(cfg.applied_at)}
              </Typography>
            </Box>
            <Button
              size="small"
              endIcon={<OpenIcon fontSize="small" />}
              onClick={() =>
                navigate(
                  `/device-templates/${active.template_id}/versions/${active.template_version_id}`
                )
              }
            >
              View Template
            </Button>
          </Stack>
          {!cfg.runtime_synchronized && (
            <Alert severity="info" sx={{ mt: 2 }}>
              PC2 runtime synchronization is <strong>pending / deferred</strong>. Instantiated
              sensors, upgrades, and rollbacks apply to the PC1 database only.
            </Alert>
          )}
        </Paper>
      )}

      <Box>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
          Active Inherited Template Sensors ({cfg.inherited_sensors.length})
        </Typography>
        <InheritedSensorTable
          sensors={cfg.inherited_sensors}
          emptyText="No active sensors have been instantiated from a template yet."
        />
      </Box>

      <Box>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
          Preserved Custom / Manual Sensors ({cfg.custom_sensors.length})
        </Typography>
        <InheritedSensorTable
          sensors={cfg.custom_sensors}
          emptyText="No custom/manual sensors on this device."
        />
      </Box>

      {inactiveSensors.length > 0 && (
        <Box>
          <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
            Deactivated / Historical Sensors ({inactiveSensors.length})
          </Typography>
          <InheritedSensorTable
            sensors={inactiveSensors}
            emptyText="No deactivated sensors."
          />
        </Box>
      )}

      <Box>
        <Typography variant="h6" sx={{ fontWeight: 700, mb: 2 }}>
          Configuration History
        </Typography>
        <TemplateConfigurationHistory
          snapshots={snapshots}
          assignments={historyQuery.data?.items ?? []}
          canManage={canManage}
          onRollbackSnapshot={(id) => openRollbackFor(id)}
        />
      </Box>

      <AssignTemplateDialog
        open={assignOpen}
        deviceId={deviceId}
        deviceCode={deviceCode}
        deviceProtocol={deviceProtocol}
        defaultHost={defaultHost}
        onClose={() => setAssignOpen(false)}
      />

      <TemplateUpgradeDialog
        open={upgradeOpen}
        deviceId={deviceId}
        deviceCode={deviceCode}
        currentVersionLabel={updates?.current_version_label ?? active?.version_label}
        availableVersions={updates?.available_versions ?? []}
        onClose={() => setUpgradeOpen(false)}
      />

      <TemplateRollbackDialog
        open={rollbackOpen}
        deviceId={deviceId}
        deviceCode={deviceCode}
        snapshots={snapshots}
        initialSnapshotId={rollbackSnapshotId}
        onClose={() => setRollbackOpen(false)}
      />
    </Stack>
  );
};
