import type { FC } from 'react';
import { Chip } from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import type {
  ConnectivityProtocol,
  TemplateStatus,
  TemplateVersionStatus,
} from '../types';
import { formatProtocolLabel, isIndustrialProtocol } from '../utils/templateFormatting';

interface TemplateStatusChipProps {
  status: TemplateStatus | TemplateVersionStatus;
  size?: 'small' | 'medium';
}

export const TemplateStatusChip: FC<TemplateStatusChipProps> = ({ status, size = 'small' }) => {
  const theme = useTheme();
  const paletteMap: Record<string, { color: string; label: string }> = {
    PUBLISHED: { color: theme.palette.success.main, label: 'PUBLISHED' },
    ACTIVE: { color: theme.palette.success.main, label: 'ACTIVE' },
    DRAFT: { color: theme.palette.warning.main, label: 'DRAFT' },
    INACTIVE: { color: theme.palette.text.secondary, label: 'INACTIVE' },
    DEPRECATED: { color: theme.palette.error.main, label: 'DEPRECATED' },
    ARCHIVED: { color: theme.palette.text.disabled, label: 'ARCHIVED' },
  };
  const cfg = paletteMap[status] ?? { color: theme.palette.text.secondary, label: status };

  return (
    <Chip
      size={size}
      label={cfg.label}
      sx={{
        fontWeight: 700,
        fontSize: size === 'small' ? '11px' : '12px',
        letterSpacing: '0.04em',
        color: cfg.color,
        bgcolor: alpha(cfg.color, 0.12),
        border: `1px solid ${alpha(cfg.color, 0.3)}`,
      }}
    />
  );
};

interface ProtocolChipProps {
  protocol?: ConnectivityProtocol | string | null;
  size?: 'small' | 'medium';
}

export const ProtocolChip: FC<ProtocolChipProps> = ({ protocol, size = 'small' }) => {
  const theme = useTheme();
  const color = isIndustrialProtocol(protocol)
    ? theme.palette.info.main
    : theme.palette.primary.main;

  return (
    <Chip
      size={size}
      variant="outlined"
      label={formatProtocolLabel(protocol)}
      sx={{
        fontWeight: 600,
        fontFamily: '"IBM Plex Mono", monospace',
        fontSize: '11px',
        color,
        borderColor: alpha(color, 0.4),
        bgcolor: alpha(color, 0.06),
      }}
    />
  );
};
