import type { FC } from 'react';
import {
  IconButton,
  Paper,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from '@mui/material';
import {
  ArchiveOutlined as ArchiveIcon,
  ContentCopy as DuplicateIcon,
  OpenInNew as OpenIcon,
} from '@mui/icons-material';
import type { DeviceTemplateSummary } from '../types';
import { formatDateTime } from '../utils/templateFormatting';
import { ProtocolChip, TemplateStatusChip } from './TemplateStatusChip';

interface TemplateTableProps {
  templates: DeviceTemplateSummary[];
  projectNames: Record<string, string>;
  canManage: boolean;
  onOpen: (template: DeviceTemplateSummary) => void;
  onDuplicate: (template: DeviceTemplateSummary) => void;
  onArchive: (template: DeviceTemplateSummary) => void;
}

export const TemplateTable: FC<TemplateTableProps> = ({
  templates,
  projectNames,
  canManage,
  onOpen,
  onDuplicate,
  onArchive,
}) => {
  return (
    <TableContainer component={Paper} variant="outlined">
      <Table size="small">
        <TableHead>
          <TableRow>
            <TableCell sx={{ fontWeight: 700 }}>Template</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Project</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Category</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Protocol</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Version</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Template Status</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>Updated</TableCell>
            <TableCell align="right" sx={{ fontWeight: 700 }}>
              Actions
            </TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {templates.map((tpl) => (
            <TableRow
              key={tpl.id}
              hover
              sx={{ cursor: 'pointer' }}
              onClick={() => onOpen(tpl)}
            >
              <TableCell>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>
                  {tpl.name}
                </Typography>
                <Typography
                  variant="caption"
                  color="text.secondary"
                  sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
                >
                  {tpl.code}
                </Typography>
              </TableCell>
              <TableCell>
                <Typography variant="body2">
                  {projectNames[tpl.project_id] || tpl.project_id.slice(0, 8)}
                </Typography>
              </TableCell>
              <TableCell>
                <Typography variant="caption" sx={{ fontWeight: 600 }}>
                  {tpl.device_category}
                </Typography>
              </TableCell>
              <TableCell>
                <ProtocolChip protocol={tpl.latest_connectivity_protocol} />
              </TableCell>
              <TableCell>
                <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
                  <Typography
                    variant="caption"
                    sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 600 }}
                  >
                    {tpl.latest_version_label ? `v${tpl.latest_version_label}` : '—'}
                  </Typography>
                  {tpl.latest_version_status && (
                    <TemplateStatusChip status={tpl.latest_version_status} />
                  )}
                </Stack>
              </TableCell>
              <TableCell>
                <TemplateStatusChip status={tpl.status} />
              </TableCell>
              <TableCell>
                <Typography variant="caption" color="text.secondary">
                  {formatDateTime(tpl.updated_at)}
                </Typography>
              </TableCell>
              <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                <Stack direction="row" spacing={0.5} sx={{ justifyContent: 'flex-end' }}>
                  <Tooltip title="Open template">
                    <IconButton size="small" onClick={() => onOpen(tpl)} aria-label="Open template">
                      <OpenIcon fontSize="small" />
                    </IconButton>
                  </Tooltip>
                  {canManage && (
                    <Tooltip title="Duplicate">
                      <IconButton
                        size="small"
                        onClick={() => onDuplicate(tpl)}
                        aria-label="Duplicate template"
                      >
                        <DuplicateIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                  )}
                  {canManage && tpl.status !== 'ARCHIVED' && (
                    <Tooltip title="Archive">
                      <IconButton
                        size="small"
                        color="warning"
                        onClick={() => onArchive(tpl)}
                        aria-label="Archive template"
                      >
                        <ArchiveIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                  )}
                </Stack>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
};
