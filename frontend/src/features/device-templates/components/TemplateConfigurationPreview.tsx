import type { FC } from 'react';
import { Box, Chip, Grid, Paper, Stack, Typography } from '@mui/material';
import type { TemplateInheritancePlanResponse } from '../types';
import { isModbusProtocol } from '../utils/templateFormatting';
import { ConfigurationDiffTable } from './ConfigurationDiffTable';
import { InheritanceConflictPanel } from './InheritanceConflictPanel';
import { InheritedSensorTable } from './InheritedSensorTable';
import { RegisterAllocationView } from './RegisterAllocationView';

interface TemplateConfigurationPreviewProps {
  plan: TemplateInheritancePlanResponse;
}

export const TemplateConfigurationPreview: FC<TemplateConfigurationPreviewProps> = ({ plan }) => {
  const allPlannedSensors = [
    ...plan.sensors_to_create,
    ...plan.sensors_unchanged,
    ...plan.existing_custom_sensors,
  ];

  return (
    <Stack spacing={2.5}>
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Grid container spacing={1.5}>
          <Grid size={{ xs: 6, sm: 3 }}>
            <Typography variant="caption" color="text.secondary">Template</Typography>
            <Typography variant="body2" sx={{ fontWeight: 700 }}>{plan.template_code}</Typography>
            <Typography variant="caption" color="text.secondary">v{plan.version_label} ({plan.version_status})</Typography>
          </Grid>
          <Grid size={{ xs: 6, sm: 3 }}>
            <Typography variant="caption" color="text.secondary">Sensors to Create</Typography>
            <Typography variant="h5" sx={{ fontWeight: 700, color: 'success.main' }}>
              {plan.sensors_to_create.length}
            </Typography>
          </Grid>
          <Grid size={{ xs: 6, sm: 3 }}>
            <Typography variant="caption" color="text.secondary">Existing Custom Preserved</Typography>
            <Typography variant="h5" sx={{ fontWeight: 700, color: 'info.main' }}>
              {plan.existing_custom_sensors.length}
            </Typography>
          </Grid>
          <Grid size={{ xs: 6, sm: 3 }}>
            <Typography variant="caption" color="text.secondary">Preview Fingerprint</Typography>
            <Typography variant="caption" sx={{ fontFamily: '"IBM Plex Mono", monospace', display: 'block' }}>
              {plan.configuration_fingerprint.slice(0, 12)}…
            </Typography>
            <Typography variant="caption" color="text.secondary">
              mutated: false · runtime: false
            </Typography>
          </Grid>
        </Grid>
      </Paper>

      <InheritanceConflictPanel conflicts={plan.conflicts} warnings={plan.warnings} />

      <Box>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
          Sensors to Instantiate ({plan.sensors_to_create.length})
        </Typography>
        <InheritedSensorTable
          sensors={plan.sensors_to_create}
          emptyText="No new sensors will be created."
        />
      </Box>

      {(plan.sensors_unchanged.length > 0 || plan.existing_custom_sensors.length > 0) && (
        <Box>
          <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
            Existing Sensors Kept ({plan.sensors_unchanged.length + plan.existing_custom_sensors.length})
          </Typography>
          <InheritedSensorTable
            sensors={[...plan.sensors_unchanged, ...plan.existing_custom_sensors]}
          />
        </Box>
      )}

      {isModbusProtocol(plan.device_protocol) && allPlannedSensors.length > 0 && (
        <Box>
          <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
            Proposed Register Allocation
          </Typography>
          <RegisterAllocationView sensors={allPlannedSensors} />
        </Box>
      )}

      <Box>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
          Protocol Configuration Defaults
        </Typography>
        <ConfigurationDiffTable diffs={plan.configuration_diffs} />
      </Box>

      <Box>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
          Capabilities Plan ({plan.capabilities_plan.length})
        </Typography>
        <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
          {plan.capabilities_plan.map((cap) => (
            <Chip
              key={cap.capability_key}
              size="small"
              color={cap.classification === 'CREATE' ? 'success' : 'default'}
              variant={cap.classification === 'CREATE' ? 'filled' : 'outlined'}
              label={`${cap.capability_key} (${cap.classification})`}
              sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
            />
          ))}
        </Stack>
      </Box>
    </Stack>
  );
};
