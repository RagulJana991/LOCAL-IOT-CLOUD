import type { FC } from 'react';
import { Chip } from '@mui/material';

type StatusStyle = {
  bg: string;
  color: string;
  border: string;
};

const STATUS_STYLE_MAP: Record<string, StatusStyle> = {
  ACTIVE: { bg: 'rgba(22, 163, 74, 0.1)', color: '#16A34A', border: 'rgba(22, 163, 74, 0.25)' },
  ONLINE: { bg: 'rgba(22, 163, 74, 0.1)', color: '#16A34A', border: 'rgba(22, 163, 74, 0.25)' },
  TRIAL: { bg: 'rgba(37, 99, 235, 0.1)', color: '#2563EB', border: 'rgba(37, 99, 235, 0.25)' },
  SUSPENDED: { bg: 'rgba(217, 119, 6, 0.1)', color: '#D97706', border: 'rgba(217, 119, 6, 0.25)' },
  WARNING: { bg: 'rgba(217, 119, 6, 0.1)', color: '#D97706', border: 'rgba(217, 119, 6, 0.25)' },
  INACTIVE: { bg: 'rgba(152, 162, 179, 0.14)', color: '#667085', border: 'rgba(152, 162, 179, 0.35)' },
  OFFLINE: { bg: 'rgba(152, 162, 179, 0.14)', color: '#667085', border: 'rgba(152, 162, 179, 0.35)' },
  EXPIRED: { bg: 'rgba(220, 38, 38, 0.1)', color: '#DC2626', border: 'rgba(220, 38, 38, 0.25)' },
  CRITICAL: { bg: 'rgba(220, 38, 38, 0.1)', color: '#DC2626', border: 'rgba(220, 38, 38, 0.25)' },
};

interface StatusChipProps {
  status: string;
  size?: 'small' | 'medium';
}

export const StatusChip: FC<StatusChipProps> = ({ status, size = 'small' }) => {
  const normalized = status?.toUpperCase();
  const style = STATUS_STYLE_MAP[normalized] ?? {
    bg: 'rgba(152, 162, 179, 0.14)',
    color: '#667085',
    border: 'rgba(152, 162, 179, 0.3)',
  };
  const isCritical = normalized === 'CRITICAL' || normalized === 'EXPIRED';

  return (
    <Chip
      label={status}
      size={size}
      sx={{
        fontWeight: 600,
        fontSize: '12px',
        letterSpacing: '0.02em',
        backgroundColor: style.bg,
        color: style.color,
        border: `1px solid ${style.border}`,
        borderRadius: '6px',
        boxShadow: isCritical ? '0 0 10px rgba(255, 69, 69, 0.2)' : 'none',
      }}
    />
  );
};
