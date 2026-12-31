import type { FC } from 'react';
import { useNavigate } from 'react-router';
import { Box, Button, Paper, Typography } from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import { ArrowBack as ArrowBackIcon, LockOutlined as LockIcon } from '@mui/icons-material';

interface TemplateAccessDeniedProps {
  title?: string;
  description?: string;
  backPath?: string;
  backLabel?: string;
}

export const TemplateAccessDenied: FC<TemplateAccessDeniedProps> = ({
  title = 'Access Restricted',
  description = 'Your account role does not have permission to view or manage device templates.',
  backPath = '/devices',
  backLabel = 'Back to Devices',
}) => {
  const theme = useTheme();
  const navigate = useNavigate();

  return (
    <Paper sx={{ p: { xs: 4, sm: 6 }, textAlign: 'center', maxWidth: 560, mx: 'auto', mt: 6 }}>
      <Box
        sx={{
          width: 56,
          height: 56,
          borderRadius: '14px',
          mx: 'auto',
          mb: 2.5,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          bgcolor: alpha(theme.palette.error.main, 0.12),
          color: theme.palette.error.main,
          border: `1px solid ${alpha(theme.palette.error.main, 0.25)}`,
        }}
      >
        <LockIcon fontSize="medium" />
      </Box>
      <Typography variant="h5" sx={{ fontWeight: 700, mb: 1 }}>
        {title}
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 3, lineHeight: 1.6 }}>
        {description}
      </Typography>
      <Button variant="outlined" startIcon={<ArrowBackIcon />} onClick={() => navigate(backPath)}>
        {backLabel}
      </Button>
    </Paper>
  );
};
