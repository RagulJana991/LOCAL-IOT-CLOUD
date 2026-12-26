import type { FC } from 'react';
import { useNavigate } from 'react-router';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  Tooltip,
  Typography,
} from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import {
  ErrorOutlined as ErrorOutlineIcon,
  OpenInNew as OpenInNewIcon,
  Refresh as RefreshIcon,
} from '@mui/icons-material';
import { EmptyState } from '../../../components/EmptyState';
import type {
  DeviceEnrollmentRecord,
  ResolvedGatewayInfo,
  ResolvedProjectInfo,
} from '../types';
import {
  formatDateTime,
  formatRelativeTime,
  shortenId,
} from '../utils/enrollmentUtils';
import { EnrollmentStatusChip } from './EnrollmentStatusChip';

interface EnrollmentHistoryTableProps {
  records: DeviceEnrollmentRecord[];
  projectsById: Record<string, ResolvedProjectInfo>;
  gatewaysById: Record<string, ResolvedGatewayInfo>;
  loading?: boolean;
  errorMessage?: string | null;
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (pageSize: number) => void;
  onRetry?: () => void;
  hasActiveFilters?: boolean;
}

export const EnrollmentHistoryTable: FC<EnrollmentHistoryTableProps> = ({
  records,
  projectsById,
  gatewaysById,
  loading = false,
  errorMessage,
  page,
  pageSize,
  total,
  onPageChange,
  onPageSizeChange,
  onRetry,
  hasActiveFilters = false,
}) => {
  const theme = useTheme();
  const navigate = useNavigate();

  return (
    <Paper sx={{ overflow: 'hidden', width: '100%' }}>
      {errorMessage ? (
        <Box sx={{ p: 3 }}>
          <Alert
            severity="error"
            action={
              onRetry && (
                <Button
                  color="inherit"
                  size="small"
                  startIcon={<RefreshIcon />}
                  onClick={onRetry}
                >
                  Retry
                </Button>
              )
            }
          >
            {errorMessage}
          </Alert>
        </Box>
      ) : (
        <>
          <TableContainer sx={{ overflowX: 'auto' }}>
            <Table sx={{ minWidth: 960 }}>
              <TableHead>
                <TableRow>
                  <TableCell>Device</TableCell>
                  <TableCell>Gateway &amp; Project</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell>Protocol</TableCell>
                  <TableCell align="center">Attempts</TableCell>
                  <TableCell>Registered</TableCell>
                  <TableCell>Source IP</TableCell>
                  <TableCell align="right">Details</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {loading ? (
                  <TableRow>
                    <TableCell colSpan={8} align="center" sx={{ py: 6 }}>
                      <CircularProgress size={28} />
                      <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>
                        Loading enrollment history…
                      </Typography>
                    </TableCell>
                  </TableRow>
                ) : records.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={8} sx={{ borderBottom: 0, p: 2 }}>
                      <EmptyState
                        title={
                          hasActiveFilters
                            ? 'No matching enrollment records'
                            : 'No device enrollments recorded yet'
                        }
                        subtitle={
                          hasActiveFilters
                            ? 'Try adjusting your search or filter criteria.'
                            : 'Enrollments will appear here once devices register with a valid enrollment token.'
                        }
                      />
                    </TableCell>
                  </TableRow>
                ) : (
                  records.map((record) => {
                    const project = projectsById[record.project_id];
                    const gateway = gatewaysById[record.gateway_id];
                    const metaBits = [record.model, record.firmware_version].filter(Boolean);

                    return (
                      <TableRow key={record.id} hover>
                        <TableCell>
                          <Typography variant="body2" sx={{ fontWeight: 600 }}>
                            {record.device_name}
                          </Typography>
                          <Typography
                            variant="caption"
                            color="primary.main"
                            sx={{
                              fontFamily: '"IBM Plex Mono", monospace',
                              display: 'block',
                            }}
                          >
                            {record.external_device_id}
                          </Typography>
                          {metaBits.length > 0 && (
                            <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                              {metaBits.join(' · ')}
                            </Typography>
                          )}
                        </TableCell>

                        <TableCell>
                          <Tooltip title={`Gateway ID: ${record.gateway_id}`}>
                            <Typography variant="body2" sx={{ fontWeight: 500 }}>
                              {gateway ? gateway.name : shortenId(record.gateway_id)}
                            </Typography>
                          </Tooltip>
                          <Tooltip title={`Project ID: ${record.project_id}`}>
                            <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                              {project ? project.name : shortenId(record.project_id)}
                            </Typography>
                          </Tooltip>
                        </TableCell>

                        <TableCell>
                          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                            <EnrollmentStatusChip status={record.status} />
                            {record.last_error && (
                              <Tooltip title={record.last_error}>
                                <ErrorOutlineIcon
                                  fontSize="small"
                                  color="error"
                                  aria-label="Enrollment error detail"
                                />
                              </Tooltip>
                            )}
                          </Box>
                        </TableCell>

                        <TableCell>
                          <Chip
                            label={record.connectivity_protocol}
                            size="small"
                            sx={{
                              fontFamily: '"IBM Plex Mono", monospace',
                              fontSize: '11px',
                              fontWeight: 500,
                              height: 22,
                              borderRadius: '6px',
                              bgcolor: alpha(theme.palette.primary.main, 0.1),
                              color: theme.palette.primary.main,
                              border: `1px solid ${alpha(theme.palette.primary.main, 0.25)}`,
                            }}
                          />
                          {record.capabilities.length > 0 && (
                            <Tooltip title={`Capabilities: ${record.capabilities.join(', ')}`}>
                              <Typography
                                variant="caption"
                                color="text.secondary"
                                sx={{ display: 'block', mt: 0.5 }}
                              >
                                {record.capabilities.length} capabilit
                                {record.capabilities.length === 1 ? 'y' : 'ies'}
                              </Typography>
                            </Tooltip>
                          )}
                        </TableCell>

                        <TableCell align="center">
                          <Typography
                            variant="body2"
                            sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
                          >
                            {record.attempt_count}
                          </Typography>
                        </TableCell>

                        <TableCell>
                          <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                            {formatDateTime(record.enrolled_at || record.created_at)}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {formatRelativeTime(record.enrolled_at || record.created_at)}
                          </Typography>
                        </TableCell>

                        <TableCell>
                          <Typography
                            variant="body2"
                            sx={{
                              fontFamily: '"IBM Plex Mono", monospace',
                              fontSize: '13px',
                              color: record.source_ip ? 'text.primary' : 'text.secondary',
                            }}
                          >
                            {record.source_ip || '—'}
                          </Typography>
                        </TableCell>

                        <TableCell align="right">
                          <Tooltip
                            title={
                              record.device_id
                                ? 'Open device profile'
                                : 'No linked device record'
                            }
                          >
                            <span>
                              <Button
                                size="small"
                                variant="outlined"
                                endIcon={<OpenInNewIcon sx={{ fontSize: 14 }} />}
                                disabled={!record.device_id}
                                onClick={() => {
                                  if (record.device_id) {
                                    navigate(`/devices/${record.device_id}`);
                                  }
                                }}
                                sx={{ whiteSpace: 'nowrap' }}
                              >
                                Device
                              </Button>
                            </span>
                          </Tooltip>
                        </TableCell>
                      </TableRow>
                    );
                  })
                )}
              </TableBody>
            </Table>
          </TableContainer>

          {!loading && total > 0 && (
            <TablePagination
              component="div"
              count={total}
              page={Math.max(0, page - 1)}
              onPageChange={(_e, nextPage) => onPageChange(nextPage + 1)}
              rowsPerPage={pageSize}
              onRowsPerPageChange={(e) => onPageSizeChange(parseInt(e.target.value, 10))}
              rowsPerPageOptions={[5, 10, 25, 50]}
            />
          )}
        </>
      )}
    </Paper>
  );
};
