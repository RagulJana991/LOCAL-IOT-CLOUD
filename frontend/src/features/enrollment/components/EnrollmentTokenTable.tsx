import type { FC } from 'react';
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  IconButton,
  LinearProgress,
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
import { Block as RevokeIcon, Refresh as RefreshIcon } from '@mui/icons-material';
import { EmptyState } from '../../../components/EmptyState';
import type {
  EnrollmentToken,
  ResolvedGatewayInfo,
  ResolvedProjectInfo,
} from '../types';
import {
  formatDateTime,
  formatRelativeTime,
  shortenId,
} from '../utils/enrollmentUtils';
import { EnrollmentStatusChip } from './EnrollmentStatusChip';

interface EnrollmentTokenTableProps {
  tokens: EnrollmentToken[];
  projectsById: Record<string, ResolvedProjectInfo>;
  gatewaysById: Record<string, ResolvedGatewayInfo>;
  loading?: boolean;
  errorMessage?: string | null;
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (pageSize: number) => void;
  onRevokeClick: (token: EnrollmentToken) => void;
  onRetry?: () => void;
  hasActiveFilters?: boolean;
}

export const EnrollmentTokenTable: FC<EnrollmentTokenTableProps> = ({
  tokens,
  projectsById,
  gatewaysById,
  loading = false,
  errorMessage,
  page,
  pageSize,
  total,
  onPageChange,
  onPageSizeChange,
  onRevokeClick,
  onRetry,
  hasActiveFilters = false,
}) => {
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
            <Table sx={{ minWidth: 880 }}>
              <TableHead>
                <TableRow>
                  <TableCell>Token</TableCell>
                  <TableCell>Project &amp; Gateway</TableCell>
                  <TableCell>Usage</TableCell>
                  <TableCell>Status</TableCell>
                  <TableCell>Created</TableCell>
                  <TableCell>Expires</TableCell>
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {loading ? (
                  <TableRow>
                    <TableCell colSpan={7} align="center" sx={{ py: 6 }}>
                      <CircularProgress size={28} />
                      <Typography variant="body2" color="text.secondary" sx={{ mt: 1.5 }}>
                        Loading enrollment tokens…
                      </Typography>
                    </TableCell>
                  </TableRow>
                ) : tokens.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} sx={{ borderBottom: 0, p: 2 }}>
                      <EmptyState
                        title={
                          hasActiveFilters
                            ? 'No matching enrollment tokens'
                            : 'No enrollment tokens issued yet'
                        }
                        subtitle={
                          hasActiveFilters
                            ? 'Try clearing or adjusting your search and filter criteria.'
                            : 'Generate an enrollment token to authorize devices to register with a gateway.'
                        }
                      />
                    </TableCell>
                  </TableRow>
                ) : (
                  tokens.map((token) => {
                    const project = projectsById[token.project_id];
                    const gateway = gatewaysById[token.gateway_id];
                    const usagePct =
                      token.max_uses > 0
                        ? Math.min(100, Math.round((token.used_count / token.max_uses) * 100))
                        : 0;
                    const isRevoked = token.status === 'REVOKED' || Boolean(token.revoked_at);

                    return (
                      <TableRow key={token.id} hover>
                        <TableCell>
                          <Typography variant="body2" sx={{ fontWeight: 600 }}>
                            {token.name}
                          </Typography>
                          <Tooltip title={`Public Token ID: ${token.token_id}`}>
                            <Typography
                              variant="caption"
                              color="text.secondary"
                              sx={{ fontFamily: '"IBM Plex Mono", monospace', display: 'block' }}
                            >
                              {token.token_id}
                            </Typography>
                          </Tooltip>
                        </TableCell>

                        <TableCell>
                          <Tooltip title={`Project ID: ${token.project_id}`}>
                            <Typography variant="body2" sx={{ fontWeight: 500 }}>
                              {project ? project.name : shortenId(token.project_id)}
                            </Typography>
                          </Tooltip>
                          <Tooltip title={`Gateway ID: ${token.gateway_id}`}>
                            <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                              {gateway ? `${gateway.name} (${gateway.protocol})` : shortenId(token.gateway_id)}
                            </Typography>
                          </Tooltip>
                        </TableCell>

                        <TableCell sx={{ minWidth: 130 }}>
                          <Typography
                            variant="body2"
                            sx={{
                              fontFamily: '"IBM Plex Mono", monospace',
                              fontSize: '13px',
                              mb: 0.5,
                            }}
                          >
                            {token.used_count} / {token.max_uses}
                          </Typography>
                          <LinearProgress
                            variant="determinate"
                            value={usagePct}
                            color={
                              token.status === 'EXHAUSTED'
                                ? 'info'
                                : token.status === 'REVOKED'
                                ? 'error'
                                : 'primary'
                            }
                            sx={{ height: 5, borderRadius: 4 }}
                          />
                        </TableCell>

                        <TableCell>
                          <EnrollmentStatusChip status={token.status} />
                          {token.revoked_at && (
                            <Tooltip title={`Revoked at ${formatDateTime(token.revoked_at)}`}>
                              <Typography
                                variant="caption"
                                color="text.secondary"
                                sx={{ display: 'block', mt: 0.5 }}
                              >
                                {formatRelativeTime(token.revoked_at)}
                              </Typography>
                            </Tooltip>
                          )}
                        </TableCell>

                        <TableCell>
                          <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                            {formatDateTime(token.created_at)}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {formatRelativeTime(token.created_at)}
                          </Typography>
                        </TableCell>

                        <TableCell>
                          <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                            {formatDateTime(token.expires_at)}
                          </Typography>
                          <Typography
                            variant="caption"
                            color={token.status === 'EXPIRED' ? 'warning.main' : 'text.secondary'}
                          >
                            {formatRelativeTime(token.expires_at)}
                          </Typography>
                        </TableCell>

                        <TableCell align="right">
                          <Tooltip
                            title={
                              isRevoked
                                ? 'Token is already revoked'
                                : 'Revoke enrollment token'
                            }
                          >
                            <span>
                              <IconButton
                                size="small"
                                color="error"
                                disabled={isRevoked}
                                onClick={() => onRevokeClick(token)}
                                aria-label={`Revoke token ${token.name}`}
                              >
                                <RevokeIcon fontSize="small" />
                              </IconButton>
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
