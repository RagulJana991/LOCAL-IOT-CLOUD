import type { FC } from 'react';
import {
  Alert,
  Box,
  Chip,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import type { TemplateVersionCompareResponse } from '../types';
import { formatJsonValue } from '../utils/templateFormatting';
import { TemplateStatusChip } from './TemplateStatusChip';

interface TemplateVersionComparisonProps {
  comparison: TemplateVersionCompareResponse;
}

export const TemplateVersionComparison: FC<TemplateVersionComparisonProps> = ({
  comparison,
}) => {
  const theme = useTheme();
  const {
    source_version: src,
    target_version: tgt,
    configuration_diffs: cfgDiffs,
    sensors_added: added,
    sensors_removed: removed,
    sensors_modified: modified,
    sensors_unchanged_count: unchangedCount,
  } = comparison;

  const hasChanges =
    cfgDiffs.length > 0 || added.length > 0 || removed.length > 0 || modified.length > 0;

  return (
    <Stack spacing={3}>
      <Paper variant="outlined" sx={{ p: 2.5 }}>
        <Stack direction="row" spacing={2} sx={{ alignItems: 'center', flexWrap: 'wrap', justifyContent: 'space-between' }}>
          <Stack direction="row" spacing={1.5} sx={{ alignItems: 'center', flexWrap: 'wrap' }}>
            <Chip
              label={`Source: v${src.version_number} (${src.version_label})`}
              sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 700 }}
            />
            <TemplateStatusChip status={src.status} />
            <Typography variant="body2" color="text.secondary">→</Typography>
            <Chip
              label={`Target: v${tgt.version_number} (${tgt.version_label})`}
              color="primary"
              sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 700 }}
            />
            <TemplateStatusChip status={tgt.status} />
          </Stack>
          <Stack direction="row" spacing={1}>
            <Chip size="small" color="success" label={`+${added.length} added`} />
            <Chip size="small" color="error" label={`-${removed.length} removed`} />
            <Chip size="small" color="warning" label={`~${modified.length} modified`} />
            <Chip size="small" variant="outlined" label={`${unchangedCount} unchanged`} />
          </Stack>
        </Stack>
      </Paper>

      {!hasChanges && (
        <Alert severity="info">
          No configuration or sensor differences were found between these two versions.
        </Alert>
      )}

      {cfgDiffs.length > 0 && (
        <Box>
          <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 1 }}>
            Configuration Changes ({cfgDiffs.length})
          </Typography>
          <TableContainer component={Paper} variant="outlined">
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell sx={{ fontWeight: 700, width: 220 }}>Field</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Source (v{src.version_label})</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Target (v{tgt.version_label})</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {cfgDiffs.map((diff) => (
                  <TableRow key={diff.field}>
                    <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 600 }}>
                      {diff.field}
                    </TableCell>
                    <TableCell sx={{ bgcolor: alpha(theme.palette.error.main, 0.05) }}>
                      <Box component="pre" sx={{ m: 0, fontSize: '12px', fontFamily: '"IBM Plex Mono", monospace', whiteSpace: 'pre-wrap' }}>
                        {formatJsonValue(diff.from_value)}
                      </Box>
                    </TableCell>
                    <TableCell sx={{ bgcolor: alpha(theme.palette.success.main, 0.05) }}>
                      <Box component="pre" sx={{ m: 0, fontSize: '12px', fontFamily: '"IBM Plex Mono", monospace', whiteSpace: 'pre-wrap' }}>
                        {formatJsonValue(diff.to_value)}
                      </Box>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        </Box>
      )}

      {added.length > 0 && (
        <Box>
          <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 1, color: 'success.main' }}>
            Added Sensors ({added.length})
          </Typography>
          <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
            {added.map((s) => (
              <Chip
                key={s.code}
                color="success"
                variant="outlined"
                label={`+ ${s.code} — ${String(s.to_sensor?.name ?? '')}`}
                sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
              />
            ))}
          </Stack>
        </Box>
      )}

      {removed.length > 0 && (
        <Box>
          <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 1, color: 'error.main' }}>
            Removed Sensors ({removed.length})
          </Typography>
          <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
            {removed.map((s) => (
              <Chip
                key={s.code}
                color="error"
                variant="outlined"
                label={`- ${s.code} — ${String(s.from_sensor?.name ?? '')}`}
                sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
              />
            ))}
          </Stack>
        </Box>
      )}

      {modified.length > 0 && (
        <Box>
          <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 1, color: 'warning.main' }}>
            Modified Sensors ({modified.length})
          </Typography>
          <Stack spacing={1.5}>
            {modified.map((s) => (
              <TableContainer key={s.code} component={Paper} variant="outlined">
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell colSpan={3} sx={{ fontWeight: 700, fontFamily: '"IBM Plex Mono", monospace' }}>
                        {s.code}
                      </TableCell>
                    </TableRow>
                    <TableRow>
                      <TableCell sx={{ fontWeight: 600, width: 200 }}>Attribute</TableCell>
                      <TableCell sx={{ fontWeight: 600 }}>Source</TableCell>
                      <TableCell sx={{ fontWeight: 600 }}>Target</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {s.changed_fields.map((f) => (
                      <TableRow key={f.field}>
                        <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace' }}>{f.field}</TableCell>
                        <TableCell sx={{ bgcolor: alpha(theme.palette.error.main, 0.05) }}>
                          <Box component="pre" sx={{ m: 0, fontSize: '12px', fontFamily: '"IBM Plex Mono", monospace', whiteSpace: 'pre-wrap' }}>
                            {formatJsonValue(f.from_value)}
                          </Box>
                        </TableCell>
                        <TableCell sx={{ bgcolor: alpha(theme.palette.success.main, 0.05) }}>
                          <Box component="pre" sx={{ m: 0, fontSize: '12px', fontFamily: '"IBM Plex Mono", monospace', whiteSpace: 'pre-wrap' }}>
                            {formatJsonValue(f.to_value)}
                          </Box>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            ))}
          </Stack>
        </Box>
      )}
    </Stack>
  );
};
