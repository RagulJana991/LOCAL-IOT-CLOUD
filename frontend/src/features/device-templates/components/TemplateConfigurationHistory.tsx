import type { FC } from 'react';
import {
  Box,
  Button,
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
import { Restore as RestoreIcon } from '@mui/icons-material';
import type { TemplateAssignmentResponse, TemplateSnapshotSummary } from '../types';
import { formatDateTime } from '../utils/templateFormatting';

interface TemplateConfigurationHistoryProps {
  snapshots: TemplateSnapshotSummary[];
  assignments: TemplateAssignmentResponse[];
  canManage: boolean;
  onRollbackSnapshot: (snapshotId: string) => void;
}

export const TemplateConfigurationHistory: FC<TemplateConfigurationHistoryProps> = ({
  snapshots,
  assignments,
  canManage,
  onRollbackSnapshot,
}) => {
  return (
    <Stack spacing={3}>
      <Box>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
          Configuration Snapshots ({snapshots.length})
        </Typography>
        {snapshots.length === 0 ? (
          <Typography variant="body2" color="text.secondary">
            No configuration snapshots captured yet. Snapshots are created automatically before
            upgrades and rollbacks.
          </Typography>
        ) : (
          <TableContainer component={Paper} variant="outlined">
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell sx={{ fontWeight: 700 }}>Type</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Captured Version</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Target</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Sensors (Active / Manual)</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Hash</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Captured By / At</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Restored</TableCell>
                  {canManage && <TableCell sx={{ fontWeight: 700 }} align="right">Action</TableCell>}
                </TableRow>
              </TableHead>
              <TableBody>
                {snapshots.map((snap) => (
                  <TableRow key={snap.id}>
                    <TableCell>
                      <Chip
                        size="small"
                        variant="outlined"
                        color={snap.snapshot_type === 'PRE_UPGRADE' ? 'primary' : 'warning'}
                        label={snap.snapshot_type}
                      />
                    </TableCell>
                    <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 600 }}>
                      v{snap.version_label}
                    </TableCell>
                    <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace' }}>
                      {snap.target_version_label ? `v${snap.target_version_label}` : '—'}
                    </TableCell>
                    <TableCell>
                      {snap.active_sensor_count} / {snap.manual_sensor_count}
                    </TableCell>
                    <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontSize: '12px' }}>
                      {snap.snapshot_hash.slice(0, 10)}…
                    </TableCell>
                    <TableCell>
                      <Typography variant="caption" sx={{ display: 'block' }}>
                        {snap.created_by_name || 'System'}
                      </Typography>
                      <Typography variant="caption" color="text.secondary">
                        {formatDateTime(snap.created_at)}
                      </Typography>
                    </TableCell>
                    <TableCell>
                      {snap.restored_count > 0 ? (
                        <Typography variant="caption">
                          {snap.restored_count}× ({formatDateTime(snap.restored_at)})
                        </Typography>
                      ) : (
                        '—'
                      )}
                    </TableCell>
                    {canManage && (
                      <TableCell align="right">
                        <Button
                          size="small"
                          variant="outlined"
                          color="warning"
                          startIcon={<RestoreIcon fontSize="small" />}
                          disabled={!snap.can_rollback}
                          onClick={() => onRollbackSnapshot(snap.id)}
                        >
                          Restore
                        </Button>
                      </TableCell>
                    )}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Box>

      <Box>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
          Assignment History ({assignments.length})
        </Typography>
        {assignments.length === 0 ? (
          <Typography variant="body2" color="text.secondary">
            No assignment history recorded.
          </Typography>
        ) : (
          <TableContainer component={Paper} variant="outlined">
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell sx={{ fontWeight: 700 }}>Template</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Version</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Source</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Assignment</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Application</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Assigned At</TableCell>
                  <TableCell sx={{ fontWeight: 700 }}>Ended At</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {assignments.map((item) => (
                  <TableRow key={item.id}>
                    <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 600 }}>
                      {item.template_code}
                    </TableCell>
                    <TableCell>v{item.version_label}</TableCell>
                    <TableCell>
                      <Chip size="small" variant="outlined" label={item.assignment_source} />
                    </TableCell>
                    <TableCell>{item.status}</TableCell>
                    <TableCell>{item.application_status || 'ASSIGNED_ONLY'}</TableCell>
                    <TableCell>{formatDateTime(item.assigned_at)}</TableCell>
                    <TableCell>{formatDateTime(item.ended_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Box>
    </Stack>
  );
};
