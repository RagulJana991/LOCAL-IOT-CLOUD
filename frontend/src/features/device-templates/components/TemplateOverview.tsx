import type { FC } from 'react';
import { Chip, Divider, Grid, Paper, Stack, Typography } from '@mui/material';
import type { DeviceTemplateDetail, TemplateVersionDetail } from '../types';
import {
  formatDateTime,
  formatRelativeTime,
  getCapabilityKey,
} from '../utils/templateFormatting';
import { countAllocatedRegisters } from '../utils/templateValidation';
import { ProtocolChip, TemplateStatusChip } from './TemplateStatusChip';

interface TemplateOverviewProps {
  template: DeviceTemplateDetail;
  version: TemplateVersionDetail | null;
  projectName?: string;
}

export const TemplateOverview: FC<TemplateOverviewProps> = ({
  template,
  version,
  projectName,
}) => {
  const sensorCount = version?.sensors.length ?? 0;
  const registerCount = version ? countAllocatedRegisters(version.sensors) : 0;

  return (
    <Stack spacing={2.5}>
      <Grid container spacing={2}>
        {[
          { label: 'Versions', value: template.version_count },
          { label: 'Sensors (Active View)', value: sensorCount },
          { label: 'Registers Allocated', value: registerCount },
          { label: 'Capabilities', value: version?.capabilities.length ?? 0 },
        ].map((kpi) => (
          <Grid key={kpi.label} size={{ xs: 6, md: 3 }}>
            <Paper variant="outlined" sx={{ p: 2 }}>
              <Typography variant="caption" color="text.secondary">
                {kpi.label}
              </Typography>
              <Typography variant="h4" sx={{ fontWeight: 700, mt: 0.5 }}>
                {kpi.value}
              </Typography>
            </Paper>
          </Grid>
        ))}
      </Grid>

      <Paper variant="outlined" sx={{ p: 2.5 }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 1.5 }}>
          Template Identity &amp; Ownership
        </Typography>
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <Typography variant="caption" color="text.secondary">Template Code</Typography>
            <Typography variant="body2" sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 600 }}>
              {template.code}
            </Typography>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <Typography variant="caption" color="text.secondary">Project</Typography>
            <Typography variant="body2" sx={{ fontWeight: 600 }}>
              {projectName || template.project_id}
            </Typography>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <Typography variant="caption" color="text.secondary">Template Status</Typography>
            <div><TemplateStatusChip status={template.status} /></div>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <Typography variant="caption" color="text.secondary">Device Category</Typography>
            <Typography variant="body2" sx={{ fontWeight: 600 }}>{template.device_category}</Typography>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <Typography variant="caption" color="text.secondary">Manufacturer</Typography>
            <Typography variant="body2">{template.manufacturer || '—'}</Typography>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <Typography variant="caption" color="text.secondary">Model</Typography>
            <Typography variant="body2">{template.model || '—'}</Typography>
          </Grid>
          <Grid size={{ xs: 12 }}>
            <Typography variant="caption" color="text.secondary">Description</Typography>
            <Typography variant="body2" sx={{ mt: 0.25 }}>
              {template.description || 'No description provided.'}
            </Typography>
          </Grid>
        </Grid>

        <Divider sx={{ my: 2 }} />
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <Typography variant="caption" color="text.secondary">Created</Typography>
            <Typography variant="body2">{formatDateTime(template.created_at)}</Typography>
            <Typography variant="caption" color="text.secondary">{formatRelativeTime(template.created_at)}</Typography>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <Typography variant="caption" color="text.secondary">Last Updated</Typography>
            <Typography variant="body2">{formatDateTime(template.updated_at)}</Typography>
            <Typography variant="caption" color="text.secondary">{formatRelativeTime(template.updated_at)}</Typography>
          </Grid>
          {version && (
            <>
              <Grid size={{ xs: 12, sm: 6, md: 3 }}>
                <Typography variant="caption" color="text.secondary">Selected Version</Typography>
                <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mt: 0.25 }}>
                  <Typography variant="body2" sx={{ fontWeight: 700, fontFamily: '"IBM Plex Mono", monospace' }}>
                    v{version.version_label}
                  </Typography>
                  <TemplateStatusChip status={version.status} />
                </Stack>
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 3 }}>
                <Typography variant="caption" color="text.secondary">Published At</Typography>
                <Typography variant="body2">{formatDateTime(version.published_at)}</Typography>
                {version.published_at && (
                  <Typography variant="caption" color="text.secondary">
                    {formatRelativeTime(version.published_at)}
                  </Typography>
                )}
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 4 }}>
                <Typography variant="caption" color="text.secondary">Equipment Protocol</Typography>
                <div style={{ marginTop: 4 }}><ProtocolChip protocol={version.connectivity_protocol} /></div>
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 4 }}>
                <Typography variant="caption" color="text.secondary">Gateway Uplink</Typography>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>
                  {version.gateway_transport_protocol || 'None'}
                </Typography>
              </Grid>
              <Grid size={{ xs: 12, sm: 6, md: 4 }}>
                <Typography variant="caption" color="text.secondary">Management Method</Typography>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>{version.management_method}</Typography>
              </Grid>
              {version.capabilities.length > 0 && (
                <Grid size={{ xs: 12 }}>
                  <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 0.75 }}>
                    Capabilities
                  </Typography>
                  <Stack direction="row" spacing={0.75} useFlexGap sx={{ flexWrap: 'wrap' }}>
                    {version.capabilities.map((cap) => (
                      <Chip
                        key={getCapabilityKey(cap)}
                        size="small"
                        label={getCapabilityKey(cap)}
                        sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
                      />
                    ))}
                  </Stack>
                </Grid>
              )}
            </>
          )}
        </Grid>
      </Paper>
    </Stack>
  );
};
