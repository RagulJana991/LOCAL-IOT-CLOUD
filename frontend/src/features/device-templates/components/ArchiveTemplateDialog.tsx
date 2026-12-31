import { useState, type FC } from 'react';
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  TextField,
  Typography,
} from '@mui/material';

interface ArchiveTemplateDialogProps {
  open: boolean;
  templateName?: string;
  templateCode?: string;
  loading?: boolean;
  error?: string | null;
  onCancel: () => void;
  onConfirm: (reason?: string) => void;
}

export const ArchiveTemplateDialog: FC<ArchiveTemplateDialogProps> = ({
  open,
  templateName,
  templateCode,
  loading = false,
  error = null,
  onCancel,
  onConfirm,
}) => {
  const [reason, setReason] = useState('');

  const handleClose = () => {
    if (loading) return;
    setReason('');
    onCancel();
  };

  return (
    <Dialog open={open} onClose={handleClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ fontWeight: 700 }}>Archive Device Template</DialogTitle>
      <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 2, pt: 1 }}>
        <Typography variant="body2" color="text.secondary">
          Archive <strong>{templateName || 'this template'}</strong>{' '}
          {templateCode ? `(${templateCode})` : ''}?
        </Typography>
        <Alert severity="warning">
          Archiving preserves all versions, existing devices, historical assignments, and telemetry.
          New assignments, edits, new versions, and enrollment bindings to this template will be
          blocked.
        </Alert>
        {error && <Alert severity="error">{error}</Alert>}
        <TextField
          label="Archival Reason (optional)"
          multiline
          minRows={2}
          fullWidth
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          disabled={loading}
          placeholder="e.g., Replaced by next-generation hardware blueprint"
        />
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button color="inherit" onClick={handleClose} disabled={loading}>
          Cancel
        </Button>
        <Button
          variant="contained"
          color="warning"
          disabled={loading}
          onClick={() => onConfirm(reason.trim() || undefined)}
        >
          {loading ? 'Archiving…' : 'Archive Template'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};
