import { useState, type FC } from 'react';
import {
  Alert,
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControl,
  FormControlLabel,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@mui/material';
import {
  Add as AddIcon,
  Block as DeprecateIcon,
  CompareArrows as CompareIcon,
  Publish as PublishIcon,
} from '@mui/icons-material';
import type { TemplateVersionCreatePayload, TemplateVersionSummary } from '../types';
import { formatDateTime } from '../utils/templateFormatting';
import { VERSION_LABEL_RE } from '../utils/templateValidation';
import { TemplateStatusChip } from './TemplateStatusChip';

interface TemplateVersionHistoryProps {
  versions: TemplateVersionSummary[];
  selectedVersionId: string;
  templateArchived: boolean;
  canManage: boolean;
  onSelectVersion: (versionId: string) => void;
  onCreateVersion: (payload: TemplateVersionCreatePayload) => Promise<void>;
  onPublishVersion: (version: TemplateVersionSummary) => void;
  onDeprecateVersion: (version: TemplateVersionSummary) => void;
  onCompare: (sourceId?: string, targetId?: string) => void;
  busy?: boolean;
}

export const TemplateVersionHistory: FC<TemplateVersionHistoryProps> = ({
  versions,
  selectedVersionId,
  templateArchived,
  canManage,
  onSelectVersion,
  onCreateVersion,
  onPublishVersion,
  onDeprecateVersion,
  onCompare,
  busy = false,
}) => {
  const [createOpen, setCreateOpen] = useState(false);
  const [label, setLabel] = useState('');
  const [cloneFromId, setCloneFromId] = useState('');
  const [cloneSensors, setCloneSensors] = useState(true);
  const [notes, setNotes] = useState('');
  const [localError, setLocalError] = useState<string | null>(null);

  const openCreate = () => {
    const latest = versions[0];
    setLabel(latest ? `${latest.version_number + 1}.0.0` : '1.0.0');
    setCloneFromId(latest?.id ?? '');
    setCloneSensors(true);
    setNotes('');
    setLocalError(null);
    setCreateOpen(true);
  };

  const handleCreate = async () => {
    if (!VERSION_LABEL_RE.test(label.trim())) {
      setLocalError('Version label must be 1–50 chars (letters, digits, ., _, +, -).');
      return;
    }
    setLocalError(null);
    try {
      await onCreateVersion({
        version_label: label.trim(),
        clone_from_version_id: cloneFromId || undefined,
        clone_sensors: cloneSensors,
        change_notes: notes.trim() || undefined,
      });
      setCreateOpen(false);
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : 'Failed to create version.');
    }
  };

  return (
    <Stack spacing={2}>
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 1.5 }}>
        <Typography variant="h6" sx={{ fontWeight: 700 }}>
          Version History ({versions.length})
        </Typography>
        <Stack direction="row" spacing={1}>
          {versions.length >= 2 && (
            <Button
              variant="outlined"
              startIcon={<CompareIcon />}
              onClick={() => onCompare(versions[1]?.id, versions[0]?.id)}
            >
              Compare Versions
            </Button>
          )}
          {canManage && !templateArchived && (
            <Button variant="contained" startIcon={<AddIcon />} onClick={openCreate} disabled={busy}>
              Create New Version
            </Button>
          )}
        </Stack>
      </Stack>

      <TableContainer component={Paper} variant="outlined">
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 700 }}>Version</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Status</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Protocol</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Sensors</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Published</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>Notes</TableCell>
              <TableCell align="right" sx={{ fontWeight: 700 }}>Actions</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {versions.map((v) => (
              <TableRow
                key={v.id}
                hover
                selected={v.id === selectedVersionId}
                sx={{ cursor: 'pointer' }}
                onClick={() => onSelectVersion(v.id)}
              >
                <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 700 }}>
                  v{v.version_number} ({v.version_label})
                </TableCell>
                <TableCell>
                  <TemplateStatusChip status={v.status} />
                </TableCell>
                <TableCell>{v.connectivity_protocol}</TableCell>
                <TableCell>{v.sensor_count}</TableCell>
                <TableCell>{v.published_at ? formatDateTime(v.published_at) : '—'}</TableCell>
                <TableCell>
                  <Typography variant="caption" color="text.secondary" noWrap sx={{ maxWidth: 220, display: 'block' }}>
                    {v.change_notes || '—'}
                  </Typography>
                </TableCell>
                <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                  <Stack direction="row" spacing={0.5} sx={{ justifyContent: 'flex-end' }}>
                    {canManage && !templateArchived && v.status === 'DRAFT' && (
                      <Button
                        size="small"
                        color="success"
                        startIcon={<PublishIcon fontSize="small" />}
                        onClick={() => onPublishVersion(v)}
                        disabled={busy}
                      >
                        Publish
                      </Button>
                    )}
                    {canManage && v.status === 'PUBLISHED' && (
                      <Button
                        size="small"
                        color="warning"
                        startIcon={<DeprecateIcon fontSize="small" />}
                        onClick={() => onDeprecateVersion(v)}
                        disabled={busy}
                      >
                        Deprecate
                      </Button>
                    )}
                  </Stack>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>

      <Dialog open={createOpen} onClose={() => setCreateOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontWeight: 700 }}>Create New Draft Version</DialogTitle>
        <DialogContent>
          <Stack spacing={2} sx={{ pt: 1 }}>
            <Alert severity="info">
              Creates a new editable <strong>DRAFT</strong> snapshot. Existing published versions
              and device assignments remain unchanged.
            </Alert>
            {localError && <Alert severity="error">{localError}</Alert>}
            <TextField
              fullWidth required size="small" label="Version Label"
              placeholder="e.g., 2.0.0"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
            />
            <FormControl fullWidth size="small">
              <InputLabel>Clone Configuration From</InputLabel>
              <Select
                label="Clone Configuration From"
                value={cloneFromId}
                onChange={(e) => setCloneFromId(e.target.value)}
              >
                <MenuItem value="">Start blank</MenuItem>
                {versions.map((v) => (
                  <MenuItem key={v.id} value={v.id}>
                    v{v.version_number} ({v.version_label}) — {v.status}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
            {cloneFromId && (
              <FormControlLabel
                control={
                  <Checkbox checked={cloneSensors} onChange={(e) => setCloneSensors(e.target.checked)} />
                }
                label="Clone all sensor definitions and register mappings"
              />
            )}
            <TextField
              fullWidth multiline minRows={2} label="Change Notes (optional)"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, py: 2 }}>
          <Button color="inherit" onClick={() => setCreateOpen(false)}>Cancel</Button>
          <Button variant="contained" onClick={handleCreate} disabled={busy}>
            Create Draft
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
};
