import type { FC } from 'react';
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Typography,
} from '@mui/material';
import type { TemplateInheritancePlanResponse } from '../types';

interface TemplateApplicationDialogProps {
  open: boolean;
  plan: TemplateInheritancePlanResponse | null;
  loading?: boolean;
  error?: string | null;
  onCancel: () => void;
  onConfirm: () => void;
}

export const TemplateApplicationDialog: FC<TemplateApplicationDialogProps> = ({
  open,
  plan,
  loading = false,
  error = null,
  onCancel,
  onConfirm,
}) => {
  return (
    <Dialog open={open} onClose={() => !loading && onCancel()} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ fontWeight: 700 }}>Confirm Configuration Application</DialogTitle>
      <DialogContent sx={{ display: 'flex', flexDirection: 'column', gap: 2, pt: 1 }}>
        {plan && (
          <Typography variant="body2" color="text.secondary">
            Apply <strong>{plan.template_code}</strong> (v{plan.version_label}) to{' '}
            <strong>{plan.device_name}</strong> ({plan.device_code})? This will create{' '}
            <strong>{plan.sensors_to_create.length}</strong> sensor(s) and preserve{' '}
            <strong>{plan.existing_custom_sensors.length}</strong> existing custom sensor(s).
          </Typography>
        )}
        <Alert severity="info">
          Configuration is instantiated in the PC1 database atomically. PC2 runtime synchronization,
          credential issuance, and device activation are <strong>not</strong> performed.
        </Alert>
        {error && <Alert severity="error">{error}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button color="inherit" onClick={onCancel} disabled={loading}>
          Cancel
        </Button>
        <Button
          variant="contained"
          color="primary"
          onClick={onConfirm}
          disabled={loading || !plan?.can_apply}
        >
          {loading ? 'Applying…' : 'Apply Configuration'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};
