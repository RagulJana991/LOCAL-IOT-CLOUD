import type { FC } from 'react';
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Stack,
  Typography,
} from '@mui/material';
import type { EnrollmentToken } from '../types';

interface RevokeTokenDialogProps {
  token: EnrollmentToken | null;
  projectLabel?: string;
  gatewayLabel?: string;
  loading?: boolean;
  errorMessage?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}

export const RevokeTokenDialog: FC<RevokeTokenDialogProps> = ({
  token,
  projectLabel,
  gatewayLabel,
  loading = false,
  errorMessage,
  onConfirm,
  onCancel,
}) => {
  return (
    <Dialog open={Boolean(token)} onClose={loading ? undefined : onCancel} maxWidth="xs" fullWidth>
      <DialogTitle sx={{ fontWeight: 700 }}>Revoke Enrollment Token</DialogTitle>
      <DialogContent dividers>
        {token && (
          <Stack spacing={2}>
            <Typography variant="body2" color="text.secondary">
              Revoking this token takes effect immediately and cannot be undone. Any new device
              registration attempt using this token will be rejected.
            </Typography>

            <Box
              sx={{
                p: 1.5,
                borderRadius: '8px',
                border: 1,
                borderColor: 'divider',
                bgcolor: (theme) =>
                  theme.palette.mode === 'dark' ? 'rgba(255,255,255,0.03)' : '#F8FAFC',
              }}
            >
              <Typography variant="subtitle2" sx={{ fontWeight: 600 }}>
                {token.name}
              </Typography>
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ display: 'block', fontFamily: '"IBM Plex Mono", monospace', mt: 0.25 }}
              >
                ID: {token.token_id}
              </Typography>
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.75 }}>
                Project: {projectLabel || token.project_id}
              </Typography>
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                Gateway: {gatewayLabel || token.gateway_id}
              </Typography>
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                Usage: {token.used_count} / {token.max_uses} registrations
              </Typography>
            </Box>

            <Typography variant="caption" color="text.secondary">
              Already enrolled devices are not deleted or modified by revoking this token.
            </Typography>

            {errorMessage && <Alert severity="error">{errorMessage}</Alert>}
          </Stack>
        )}
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button onClick={onCancel} color="inherit" disabled={loading}>
          Cancel
        </Button>
        <Button
          onClick={onConfirm}
          variant="contained"
          color="error"
          disabled={loading}
        >
          {loading ? 'Revoking…' : 'Revoke Token'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};
