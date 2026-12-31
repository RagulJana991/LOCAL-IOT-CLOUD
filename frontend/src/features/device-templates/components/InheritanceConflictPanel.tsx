import type { FC } from 'react';
import { Alert, Box, Chip, Paper, Stack, Typography } from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import type { InheritanceConflict } from '../types';
import { formatJsonValue } from '../utils/templateFormatting';

interface InheritanceConflictPanelProps {
  conflicts: InheritanceConflict[];
  warnings?: string[];
}

export const InheritanceConflictPanel: FC<InheritanceConflictPanelProps> = ({
  conflicts,
  warnings = [],
}) => {
  const theme = useTheme();
  const blocking = conflicts.filter((c) => c.severity === 'BLOCKING');
  const review = conflicts.filter((c) => c.severity !== 'BLOCKING');

  if (conflicts.length === 0 && warnings.length === 0) {
    return (
      <Alert severity="success">
        No conflicts or warnings detected. Configuration is ready to apply.
      </Alert>
    );
  }

  return (
    <Stack spacing={1.5}>
      {blocking.length > 0 && (
        <Alert severity="error">
          <strong>{blocking.length} blocking conflict(s)</strong> must be resolved before applying:
        </Alert>
      )}

      {conflicts.map((c, idx) => {
        const isBlocking = c.severity === 'BLOCKING';
        const color = isBlocking ? theme.palette.error.main : theme.palette.warning.main;
        return (
          <Paper
            key={`${c.code}-${c.field}-${idx}`}
            variant="outlined"
            sx={{
              p: 1.75,
              borderLeft: `4px solid ${color}`,
              bgcolor: alpha(color, 0.05),
            }}
          >
            <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', alignItems: 'center', mb: 0.75 }}>
              <Chip
                size="small"
                label={c.classification}
                sx={{
                  fontWeight: 700,
                  fontSize: '10px',
                  color,
                  bgcolor: alpha(color, 0.14),
                }}
              />
              <Typography variant="caption" sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 700 }}>
                {c.code}
              </Typography>
              <Typography variant="caption" color="text.secondary" sx={{ fontFamily: '"IBM Plex Mono", monospace' }}>
                {c.field}
              </Typography>
            </Stack>
            <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>
              {c.message}
            </Typography>
            {(c.existing_value !== undefined || c.proposed_value !== undefined) && (
              <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mb: 0.5 }}>
                {c.existing_value !== undefined && (
                  <Typography variant="caption" color="text.secondary">
                    Existing: <code>{formatJsonValue(c.existing_value)}</code>
                  </Typography>
                )}
                {c.proposed_value !== undefined && (
                  <Typography variant="caption" color="text.secondary">
                    Proposed: <code>{formatJsonValue(c.proposed_value)}</code>
                  </Typography>
                )}
              </Box>
            )}
            <Typography variant="caption" color="text.secondary">
              Resolution: {c.resolution}
            </Typography>
          </Paper>
        );
      })}

      {review.length === 0 && blocking.length === 0 && warnings.length > 0 && (
        <Alert severity="info">
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </Alert>
      )}
    </Stack>
  );
};
