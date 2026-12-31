import { useEffect, useState, type FC } from 'react';
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControl,
  InputLabel,
  MenuItem,
  Select,
  Stack,
  TextField,
} from '@mui/material';
import type { DeviceTemplateDuplicatePayload, DeviceTemplateSummary } from '../types';
import { TEMPLATE_CODE_RE, VERSION_LABEL_RE } from '../utils/templateValidation';

interface DuplicateTemplateDialogProps {
  open: boolean;
  template: DeviceTemplateSummary | null;
  projects: Array<{ id: string; name: string }>;
  loading?: boolean;
  error?: string | null;
  onCancel: () => void;
  onConfirm: (payload: DeviceTemplateDuplicatePayload) => void;
}

export const DuplicateTemplateDialog: FC<DuplicateTemplateDialogProps> = ({
  open,
  template,
  projects,
  loading = false,
  error = null,
  onCancel,
  onConfirm,
}) => {
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [targetProjectId, setTargetProjectId] = useState('');
  const [versionLabel, setVersionLabel] = useState('1.0.0');
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    if (open && template) {
      setCode(`${template.code.slice(0, 56)}-COPY`);
      setName(`${template.name} (Copy)`);
      setDescription(template.description ?? '');
      setTargetProjectId(template.project_id);
      setVersionLabel('1.0.0');
      setLocalError(null);
    }
  }, [open, template]);

  const handleSubmit = () => {
    const cleanCode = code.trim().toUpperCase();
    if (!TEMPLATE_CODE_RE.test(cleanCode)) {
      setLocalError('Code must be 2–64 chars using letters, digits, ., _, or -.');
      return;
    }
    if (name.trim().length < 2) {
      setLocalError('Name must be at least 2 characters.');
      return;
    }
    if (!VERSION_LABEL_RE.test(versionLabel.trim())) {
      setLocalError('Invalid initial version label.');
      return;
    }
    setLocalError(null);
    onConfirm({
      code: cleanCode,
      name: name.trim(),
      description: description.trim() || null,
      target_project_id: targetProjectId || undefined,
      version_label: versionLabel.trim(),
    });
  };

  return (
    <Dialog open={open} onClose={() => !loading && onCancel()} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ fontWeight: 700 }}>Duplicate Device Template</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ pt: 1 }}>
          <Alert severity="info">
            Creates an independent template with its latest configuration and sensors cloned into a
            new <strong>DRAFT</strong> v1 snapshot.
          </Alert>
          {(localError || error) && <Alert severity="error">{localError || error}</Alert>}
          <TextField
            label="New Template Code"
            required
            fullWidth
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            disabled={loading}
          />
          <TextField
            label="New Template Name"
            required
            fullWidth
            value={name}
            onChange={(e) => setName(e.target.value)}
            disabled={loading}
          />
          <FormControl fullWidth size="small" disabled={loading}>
            <InputLabel>Target Project</InputLabel>
            <Select
              label="Target Project"
              value={targetProjectId}
              onChange={(e) => setTargetProjectId(e.target.value)}
            >
              {projects.map((p) => (
                <MenuItem key={p.id} value={p.id}>
                  {p.name}
                </MenuItem>
              ))}
            </Select>
          </FormControl>
          <TextField
            label="Initial Draft Version Label"
            fullWidth
            size="small"
            value={versionLabel}
            onChange={(e) => setVersionLabel(e.target.value)}
            disabled={loading}
          />
          <TextField
            label="Description (optional)"
            multiline
            minRows={2}
            fullWidth
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            disabled={loading}
          />
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button color="inherit" onClick={onCancel} disabled={loading}>
          Cancel
        </Button>
        <Button variant="contained" onClick={handleSubmit} disabled={loading}>
          {loading ? 'Duplicating…' : 'Duplicate Template'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};
