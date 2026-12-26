import { useEffect, useState, type FC } from 'react';
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControlLabel,
  Grid,
  IconButton,
  Stack,
  Tooltip,
  Typography,
} from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import {
  Check as CheckIcon,
  ContentCopy as CopyIcon,
  Visibility as VisibilityIcon,
  VisibilityOff as VisibilityOffIcon,
  Key as KeyIcon,
} from '@mui/icons-material';
import type { EnrollmentTokenCreated } from '../types';
import { formatDateTime } from '../utils/enrollmentUtils';

interface TokenSecretDialogProps {
  createdToken: EnrollmentTokenCreated | null;
  projectLabel?: string;
  gatewayLabel?: string;
  onClose: () => void;
}

export const TokenSecretDialog: FC<TokenSecretDialogProps> = ({
  createdToken,
  projectLabel,
  gatewayLabel,
  onClose,
}) => {
  const theme = useTheme();
  const [revealed, setRevealed] = useState(true);
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState<string | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);

  // Reset ephemeral local UI flags whenever a new token is shown or closed.
  useEffect(() => {
    setRevealed(true);
    setCopied(false);
    setCopyError(null);
    setAcknowledged(false);
  }, [createdToken?.id]);

  const handleCopy = async () => {
    if (!createdToken?.enrollment_token) return;
    setCopyError(null);
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(createdToken.enrollment_token);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 2500);
      } else {
        setCopyError('Clipboard access is unavailable in this browser context. Please select and copy the token manually.');
      }
    } catch {
      setCopyError('Could not copy automatically. Please reveal, select, and copy the token manually.');
    }
  };

  const handleSafeClose = () => {
    setRevealed(false);
    setCopied(false);
    setCopyError(null);
    setAcknowledged(false);
    onClose();
  };

  return (
    <Dialog
      open={Boolean(createdToken)}
      onClose={(_event, reason) => {
        // Prevent accidental dismissal that could lose a one-time secret.
        if (reason === 'backdropClick' || reason === 'escapeKeyDown') {
          return;
        }
        handleSafeClose();
      }}
      maxWidth="sm"
      fullWidth
    >
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1.5, pb: 1.5 }}>
        <Box
          sx={{
            width: 36,
            height: 36,
            borderRadius: '10px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            bgcolor: alpha(theme.palette.success.main, 0.12),
            color: theme.palette.success.main,
          }}
        >
          <KeyIcon fontSize="small" />
        </Box>
        <Box>
          <Typography variant="h6" sx={{ fontWeight: 700, lineHeight: 1.2 }}>
            Enrollment Token Created
          </Typography>
          <Typography variant="caption" color="text.secondary">
            One-time secret — copy and store securely
          </Typography>
        </Box>
      </DialogTitle>

      <DialogContent dividers>
        {createdToken && (
          <Stack spacing={2.5}>
            <Alert severity="warning">
              This enrollment token secret is displayed <strong>only once</strong>. It is hashed on
              the server and is never persisted in browser storage or application caches. Once you
              close this dialog, it cannot be retrieved again.
            </Alert>

            <Box>
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.04em' }}
              >
                Enrollment Token Secret
              </Typography>
              <Box
                sx={{
                  mt: 0.75,
                  p: 1.5,
                  borderRadius: '10px',
                  bgcolor: theme.palette.mode === 'dark' ? '#0B1120' : '#0F172A',
                  border: `1px solid ${alpha(theme.palette.primary.main, 0.35)}`,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 1,
                }}
              >
                <Typography
                  component="code"
                  sx={{
                    flex: 1,
                    minWidth: 0,
                    fontFamily: '"IBM Plex Mono", monospace',
                    fontSize: '13px',
                    color: '#34D399',
                    wordBreak: 'break-all',
                    userSelect: revealed ? 'all' : 'none',
                  }}
                >
                  {revealed
                    ? createdToken.enrollment_token
                    : '•'.repeat(Math.min(createdToken.enrollment_token.length, 48))}
                </Typography>

                <Tooltip title={revealed ? 'Hide secret' : 'Reveal secret'}>
                  <IconButton
                    size="small"
                    onClick={() => setRevealed((prev) => !prev)}
                    aria-label={revealed ? 'Hide secret' : 'Reveal secret'}
                    sx={{ color: '#94A3B8', '&:hover': { color: '#FFFFFF' } }}
                  >
                    {revealed ? <VisibilityOffIcon fontSize="small" /> : <VisibilityIcon fontSize="small" />}
                  </IconButton>
                </Tooltip>

                <Button
                  size="small"
                  variant="contained"
                  color={copied ? 'success' : 'primary'}
                  startIcon={copied ? <CheckIcon /> : <CopyIcon />}
                  onClick={handleCopy}
                  sx={{ flexShrink: 0, px: 1.75 }}
                >
                  {copied ? 'Copied' : 'Copy'}
                </Button>
              </Box>
              {copyError && (
                <Alert severity="error" sx={{ mt: 1 }}>
                  {copyError}
                </Alert>
              )}
            </Box>

            <Box
              sx={{
                p: 1.5,
                borderRadius: '8px',
                bgcolor: theme.palette.mode === 'dark' ? alpha('#FFFFFF', 0.03) : '#F8FAFC',
                border: `1px solid ${theme.palette.divider}`,
              }}
            >
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 0.5, fontWeight: 600 }}>
                Device Registration Usage
              </Typography>
              <Typography
                component="code"
                sx={{
                  fontFamily: '"IBM Plex Mono", monospace',
                  fontSize: '12px',
                  color: 'text.primary',
                }}
              >
                Authorization: Bearer &lt;enrollment_token&gt;
              </Typography>
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
                Send over HTTPS to <code>POST /api/v1/enrollment/register</code>. Never pass the token in query parameters or the request body.
              </Typography>
            </Box>

            <Divider />

            <Grid container spacing={2}>
              <Grid size={{ xs: 12, sm: 6 }}>
                <Typography variant="caption" color="text.secondary">
                  Token Name
                </Typography>
                <Typography variant="body2" sx={{ fontWeight: 600 }}>
                  {createdToken.name}
                </Typography>
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <Typography variant="caption" color="text.secondary">
                  Public Token ID
                </Typography>
                <Typography
                  variant="body2"
                  sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
                >
                  {createdToken.token_id}
                </Typography>
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <Typography variant="caption" color="text.secondary">
                  Project
                </Typography>
                <Typography variant="body2" sx={{ fontWeight: 500 }}>
                  {projectLabel || createdToken.project_id}
                </Typography>
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <Typography variant="caption" color="text.secondary">
                  Gateway
                </Typography>
                <Typography variant="body2" sx={{ fontWeight: 500 }}>
                  {gatewayLabel || createdToken.gateway_id}
                </Typography>
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <Typography variant="caption" color="text.secondary">
                  Max Registrations
                </Typography>
                <Typography variant="body2" sx={{ fontWeight: 500 }}>
                  {createdToken.max_uses}
                </Typography>
              </Grid>
              <Grid size={{ xs: 12, sm: 6 }}>
                <Typography variant="caption" color="text.secondary">
                  Expires At
                </Typography>
                <Typography variant="body2" sx={{ fontWeight: 500 }}>
                  {formatDateTime(createdToken.expires_at)}
                </Typography>
              </Grid>
            </Grid>

            <FormControlLabel
              control={
                <Checkbox
                  checked={acknowledged}
                  onChange={(e) => setAcknowledged(e.target.checked)}
                />
              }
              label={
                <Typography variant="body2">
                  I have securely stored this enrollment token and understand it will not be shown again.
                </Typography>
              }
            />
          </Stack>
        )}
      </DialogContent>

      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button
          variant="contained"
          onClick={handleSafeClose}
          disabled={!acknowledged && !copied}
        >
          Done
        </Button>
      </DialogActions>
    </Dialog>
  );
};
