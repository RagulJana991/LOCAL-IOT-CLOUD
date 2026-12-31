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
import type { ChangeClassification, ConfigurationDiffEntry } from '../types';
import { formatJsonValue } from '../utils/templateFormatting';

interface ConfigurationDiffTableProps {
  diffs: ConfigurationDiffEntry[];
}

function classColor(cls: ChangeClassification, theme: Theme): string {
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

export const ConfigurationDiffTable: FC<ConfigurationDiffTableProps> = ({ diffs }) => {
  const theme = useTheme();
  if (diffs.length === 0) {
    return (
      <Typography variant="body2" color="text.secondary">
        No protocol configuration differences detected.
      </Typography>
    );
  }

  return (
    <TableContainer component={Paper} variant="outlined">
      <Table size="small">
        <TableHead>
          <TableRow>
            <TableCell sx={{ fontWeight: 700 }}>Setting</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Existing</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Proposed</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Action</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {diffs.map((d) => {
            const color = classColor(d.classification, theme);
            return (
              <TableRow key={`${d.section}:${d.field}`}>
                <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 600 }}>
                  {d.field}
                </TableCell>
                <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontSize: '12px' }}>
                  {formatJsonValue(d.existing_value)}
                </TableCell>
                <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontSize: '12px' }}>
                  {formatJsonValue(d.proposed_value)}
                </TableCell>
                <TableCell>
                  <Chip
                    size="small"
                    label={d.classification}
                    sx={{
                      fontWeight: 700,
                      fontSize: '10px',
                      color,
                      bgcolor: alpha(color, 0.12),
                    }}
                  />
                  {d.note && (
                    <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.25 }}>
                      {d.note}
                    </Typography>
                  )}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </TableContainer>
  );
};
