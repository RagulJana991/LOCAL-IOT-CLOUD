import type { FC } from 'react';
import {
  Box,
  Button,
  Card,
  CardActions,
  CardContent,
  Divider,
  IconButton,
  Stack,
  Tooltip,
  Typography,
} from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import {
  ArchiveOutlined as ArchiveIcon,
  ContentCopy as DuplicateIcon,
  DeveloperBoard as BoardIcon,
  Memory as ChipIcon,
  OpenInNew as OpenIcon,
  PrecisionManufacturing as IndustrialIcon,
  Router as RouterIcon,
} from '@mui/icons-material';
import type { DeviceTemplateSummary } from '../types';
import { formatDateTime } from '../utils/templateFormatting';
import { ProtocolChip, TemplateStatusChip } from './TemplateStatusChip';

interface TemplateCardProps {
  template: DeviceTemplateSummary;
  projectName?: string;
  canManage: boolean;
  onOpen: (template: DeviceTemplateSummary) => void;
  onDuplicate: (template: DeviceTemplateSummary) => void;
  onArchive: (template: DeviceTemplateSummary) => void;
}

function getCategoryIcon(category: string) {
  switch (category) {
    case 'INDUSTRIAL':
      return <IndustrialIcon fontSize="small" />;
    case 'EMBEDDED':
      return <ChipIcon fontSize="small" />;
    case 'LINUX':
      return <RouterIcon fontSize="small" />;
    default:
      return <BoardIcon fontSize="small" />;
  }
}

export const TemplateCard: FC<TemplateCardProps> = ({
  template,
  projectName,
  canManage,
  onOpen,
  onDuplicate,
  onArchive,
}) => {
  const theme = useTheme();
  const displayVersionStatus = template.published_version_id
    ? 'PUBLISHED'
    : template.latest_version_status ?? template.status;
  const isArchived = template.status === 'ARCHIVED';

  return (
    <Card
      variant="outlined"
      sx={{
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        borderRadius: 2.5,
        transition: 'border-color 0.15s ease, transform 0.15s ease',
        '&:hover': {
          borderColor: alpha(theme.palette.primary.main, 0.55),
          transform: 'translateY(-1px)',
        },
      }}
    >
      <CardContent sx={{ flex: 1, pb: 1.5 }}>
        <Stack direction="row" spacing={1} sx={{ justifyContent: 'space-between', alignItems: 'flex-start', mb: 1.5 }}>
          <Box
            sx={{
              width: 38,
              height: 38,
              borderRadius: '10px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              bgcolor: alpha(theme.palette.primary.main, 0.1),
              color: theme.palette.primary.main,
              flexShrink: 0,
            }}
          >
            {getCategoryIcon(template.device_category)}
          </Box>
          <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
            {isArchived ? (
              <TemplateStatusChip status="ARCHIVED" />
            ) : (
              <TemplateStatusChip status={displayVersionStatus} />
            )}
          </Stack>
        </Stack>

        <Typography
          variant="subtitle1"
          sx={{ fontWeight: 700, lineHeight: 1.3, cursor: 'pointer' }}
          onClick={() => onOpen(template)}
          noWrap
        >
          {template.name}
        </Typography>
        <Typography
          variant="caption"
          sx={{
            display: 'block',
            fontFamily: '"IBM Plex Mono", monospace',
            color: 'text.secondary',
            mb: 1.5,
          }}
        >
          {template.code}
        </Typography>

        <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', mb: 1.5 }}>
          <ProtocolChip protocol={template.latest_connectivity_protocol} />
          <Typography
            variant="caption"
            sx={{
              px: 1,
              py: 0.3,
              borderRadius: 1,
              bgcolor: 'action.hover',
              fontWeight: 600,
              fontFamily: '"IBM Plex Mono", monospace',
            }}
          >
            {template.published_version_label
              ? `v${template.published_version_label}`
              : template.latest_version_label
              ? `v${template.latest_version_label}`
              : 'v—'}
          </Typography>
        </Stack>

        <Stack spacing={0.5}>
          <Typography variant="caption" color="text.secondary" noWrap>
            Project: <strong>{projectName || template.project_id.slice(0, 8)}</strong>
          </Typography>
          <Typography variant="caption" color="text.secondary" noWrap>
            Versions: <strong>{template.version_count}</strong> · Category:{' '}
            <strong>{template.device_category}</strong>
          </Typography>
          {(template.manufacturer || template.model) && (
            <Typography variant="caption" color="text.secondary" noWrap>
              {[template.manufacturer, template.model].filter(Boolean).join(' · ')}
            </Typography>
          )}
          <Typography variant="caption" color="text.secondary">
            Updated {formatDateTime(template.updated_at)}
          </Typography>
        </Stack>
      </CardContent>

      <Divider />
      <CardActions sx={{ px: 2, py: 1.25, justifyContent: 'space-between' }}>
        <Button size="small" endIcon={<OpenIcon fontSize="small" />} onClick={() => onOpen(template)}>
          {canManage && !isArchived ? 'Open Editor' : 'View'}
        </Button>

        {canManage && (
          <Stack direction="row" spacing={0.5}>
            <Tooltip title="Duplicate template">
              <IconButton size="small" onClick={() => onDuplicate(template)} aria-label="Duplicate template">
                <DuplicateIcon fontSize="small" />
              </IconButton>
            </Tooltip>
            {!isArchived && (
              <Tooltip title="Archive template">
                <IconButton
                  size="small"
                  color="warning"
                  onClick={() => onArchive(template)}
                  aria-label="Archive template"
                >
                  <ArchiveIcon fontSize="small" />
                </IconButton>
              </Tooltip>
            )}
          </Stack>
        )}
      </CardActions>
    </Card>
  );
};
