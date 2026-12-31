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

interface PublishTemplateDialogProps {
  open: boolean;
  templateName?: string;
  versionLabel?: string;
  loading?: boolean;
  error?: string | null;
  onCancel: () => void;
  onConfirm: (changeNotes?: string) => void;
}

export const PublishTemplateDialog: FC<PublishTemplateDialogProps> = ({
  open,
  templateName,
  versionLabel,
  loading = false,
  error = null,
  onCancel,
  onConfirm,
}) => {
  const [notes, setNotes] = useState('');

  const handleClose = () => {
    if (loading) return;
    setNotes('');
    onCancel();
  };

  return (
    <Dialog open={open} onClose={handleClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ fontWeight: 700 }}>Publish Template Version</DialogTitle>
      <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 2, pt: 1 }}>
        <Typography variant="body2" color="text.secondary">
          You are publishing <strong>{templateName || 'this template'}</strong>{' '}
          {versionLabel ? (
            <>
              version <strong>v{versionLabel}</strong>
            </>
          ) : null}
          .
        </Typography>
        <Alert severity="info">
          Once published, this version&apos;s configuration and sensor definitions become{' '}
          <strong>immutable</strong>. Future edits require creating a new DRAFT version. Publishing
          never modifies existing device assignments automatically.
        </Alert>
        {error && <Alert severity="error">{error}</Alert>}
        <TextField
          label="Release / Change Notes (optional)"
          multiline
          minRows={2}
          fullWidth
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          disabled={loading}
          placeholder="Summarize what changed in this published snapshot..."
        />
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button color="inherit" onClick={handleClose} disabled={loading}>
          Cancel
        </Button>
        <Button
          variant="contained"
          color="success"
          disabled={loading}
          onClick={() => onConfirm(notes.trim() || undefined)}
        >
          {loading ? 'Publishing…' : 'Publish Version'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};
