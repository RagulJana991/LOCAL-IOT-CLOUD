import type { FC } from 'react';
import {
  Chip,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import { alpha, useTheme, type Theme } from '@mui/material/styles';
import type { ChangeClassification, SensorPlanEntry } from '../types';

interface InheritedSensorTableProps {
  sensors: SensorPlanEntry[];
  emptyText?: string;
}

function getBadgeColor(cls: ChangeClassification, theme: Theme): string {
  switch (cls) {
    case 'CREATE':
      return theme.palette.success.main;
    case 'PRESERVE':
      return theme.palette.info.main;
    case 'REVIEW':
      return theme.palette.warning.main;
    case 'CONFLICT':
    case 'BLOCKED':
      return theme.palette.error.main;
    default:
      return theme.palette.text.secondary;
  }
}

export const InheritedSensorTable: FC<InheritedSensorTableProps> = ({
  sensors,
  emptyText = 'No sensors in this section.',
}) => {
  const theme = useTheme();
  if (sensors.length === 0) {
    return (
      <Typography variant="body2" color="text.secondary">
        {emptyText}
      </Typography>
    );
  }

  return (
    <TableContainer component={Paper} variant="outlined">
      <Table size="small">
        <TableHead>
          <TableRow>
            <TableCell sx={{ fontWeight: 700 }}>Sensor</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Data Type</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Calibration</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Register Mapping</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Origin</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Plan</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {sensors.map((s) => {
            const color = getBadgeColor(s.classification, theme);
            const rm = s.register_mapping;
            return (
              <TableRow key={`${s.code}:${s.existing_sensor_id ?? s.template_sensor_id ?? 'new'}`}>
                <TableCell>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>
                    {s.name}
                  </Typography>
                  <Typography variant="caption" color="text.secondary" sx={{ fontFamily: '"IBM Plex Mono", monospace' }}>
                    {s.code}{s.unit ? ` · ${s.unit}` : ''}
                  </Typography>
                </TableCell>
                <TableCell>{s.data_type}</TableCell>
                <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontSize: '12px' }}>
                  ×{s.calibration_scale} + {s.calibration_offset}
                </TableCell>
                <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontSize: '12px' }}>
                  {rm
                    ? `FC${rm.function_code} U${rm.unit_id} @${rm.register_address} (${rm.data_type.toUpperCase()}×${rm.register_count})`
                    : '—'}
                </TableCell>
                <TableCell>
                  <Chip size="small" variant="outlined" label={s.source} />
                </TableCell>
                <TableCell>
                  <Chip
                    size="small"
                    label={s.classification}
                    sx={{
                      fontWeight: 700,
                      fontSize: '10px',
                      color,
                      bgcolor: alpha(color, 0.12),
                    }}
                  />
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </TableContainer>
  );
};
