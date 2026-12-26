import type { FC } from 'react';
import { useNavigate } from 'react-router';
import { Box, Button, Paper, Typography } from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import { LockOutlined as LockIcon, ArrowBack as ArrowBackIcon } from '@mui/icons-material';

interface EnrollmentAccessDeniedProps {
  title?: string;
  description?: string;
}

export const EnrollmentAccessDenied: FC<EnrollmentAccessDeniedProps> = ({
  title = 'Administrator Access Required',
  description = 'Device enrollment token management and enrollment history are restricted to Super Admin and Org Admin accounts.',
}) => {
  const theme = useTheme();
  const navigate = useNavigate();

  return (
    <Paper
      sx={{
        p: { xs: 4, sm: 6 },
        textAlign: 'center',
        maxWidth: 560,
        mx: 'auto',
        mt: 6,
      }}
    >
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
      <Button
        variant="outlined"
        startIcon={<ArrowBackIcon />}
        onClick={() => navigate('/devices')}
      >
        Back to Devices
      </Button>
    </Paper>
  );
};
