import type { FC } from 'react';
import { Chip } from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';

interface StatusConfig {
  label: string;
  colorKey: 'success' | 'warning' | 'error' | 'info' | 'secondary' | 'neutral';
}

const STATUS_CONFIG: Record<string, StatusConfig> = {
  // Token statuses
  ACTIVE: { label: 'Active', colorKey: 'success' },
  EXPIRED: { label: 'Expired', colorKey: 'warning' },
  EXHAUSTED: { label: 'Exhausted', colorKey: 'info' },
  REVOKED: { label: 'Revoked', colorKey: 'error' },
  // Enrollment record statuses
  PENDING: { label: 'Pending', colorKey: 'warning' },
  PROVISIONING: { label: 'Provisioning', colorKey: 'info' },
  PROVISIONED: { label: 'Provisioned', colorKey: 'secondary' },
  FAILED: { label: 'Failed', colorKey: 'error' },
  SUSPENDED: { label: 'Suspended', colorKey: 'error' },
};

interface EnrollmentStatusChipProps {
  status: string;
  size?: 'small' | 'medium';
}

export const EnrollmentStatusChip: FC<EnrollmentStatusChipProps> = ({
  status,
  size = 'small',
}) => {
  const theme = useTheme();
  const normalized = (status || '').toUpperCase();
  const config = STATUS_CONFIG[normalized] ?? {
    label: status || 'Unknown',
    colorKey: 'neutral' as const,
  };

  let mainColor: string;
  if (config.colorKey === 'neutral') {
    mainColor = theme.palette.text.secondary;
  } else {
    mainColor = theme.palette[config.colorKey].main;
  }

  return (
    <Chip
      label={config.label}
      size={size}
      sx={{
        fontWeight: 600,
        fontSize: '11px',
        letterSpacing: '0.03em',
        textTransform: 'uppercase',
        borderRadius: '6px',
        height: size === 'small' ? 24 : 28,
        color: theme.palette.mode === 'dark' ? alpha(mainColor, 0.98) : mainColor,
        backgroundColor: alpha(mainColor, theme.palette.mode === 'dark' ? 0.16 : 0.1),
        border: `1px solid ${alpha(mainColor, theme.palette.mode === 'dark' ? 0.35 : 0.28)}`,
      }}
    />
  );
};
