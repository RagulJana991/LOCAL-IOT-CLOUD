import type { FC } from 'react';
import { Chip, Grid, Paper, Typography } from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import type { ApplicationStatus } from '../types';

interface TemplateApplicationStatusProps {
  hasAssignment: boolean;
  configurationApplied: boolean;
  applicationStatus?: ApplicationStatus | null;
  runtimeSynchronized: boolean;
  credentialsProvisioned: boolean;
  deviceStatus: string;
  enrollmentStatus?: string | null;
}

export const TemplateApplicationStatus: FC<TemplateApplicationStatusProps> = ({
  hasAssignment,
  configurationApplied,
  applicationStatus,
  runtimeSynchronized,
  credentialsProvisioned,
  deviceStatus,
  enrollmentStatus,
}) => {
  const theme = useTheme();
  const cards = [
    {
      label: 'Template Assigned',
      value: hasAssignment ? 'YES' : 'NO',
      color: hasAssignment ? theme.palette.success.main : theme.palette.text.secondary,
    },
    {
      label: 'DB Config Instantiated',
      value: configurationApplied ? applicationStatus || 'APPLIED' : applicationStatus || 'NOT APPLIED',
      color: configurationApplied ? theme.palette.success.main : theme.palette.warning.main,
    },
    {
      label: 'PC2 Runtime Sync',
      value: runtimeSynchronized ? 'SYNCHRONIZED' : 'PENDING / DEFERRED',
      color: runtimeSynchronized ? theme.palette.success.main : theme.palette.warning.main,
    },
    {
      label: 'Credentials',
      value: credentialsProvisioned ? 'PROVISIONED' : 'NOT ISSUED',
      color: credentialsProvisioned ? theme.palette.info.main : theme.palette.text.secondary,
    },
    {
      label: 'Device State',
      value: enrollmentStatus ? `${deviceStatus} · ${enrollmentStatus}` : deviceStatus,
      color: deviceStatus === 'ACTIVE' ? theme.palette.success.main : theme.palette.warning.main,
    },
  ];

  return (
    <Grid container spacing={1.5}>
      {cards.map((c) => (
        <Grid key={c.label} size={{ xs: 6, sm: 4, md: 2.4 }}>
          <Paper variant="outlined" sx={{ p: 1.5, height: '100%' }}>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 0.75 }}>
              {c.label}
            </Typography>
            <Chip
              size="small"
              label={c.value}
              sx={{
                fontWeight: 700,
                fontSize: '10px',
                color: c.color,
                bgcolor: alpha(c.color, 0.12),
                border: `1px solid ${alpha(c.color, 0.28)}`,
              }}
            />
          </Paper>
        </Grid>
      ))}
    </Grid>
  );
};
