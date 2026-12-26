import React from 'react';
import {
  AppBar,
  Avatar,
  Badge,
  Box,
  IconButton,
  InputBase,
  Menu,
  MenuItem,
  Toolbar,
  Tooltip,
  Typography,
  useMediaQuery,
} from '@mui/material';
import {
  Search as SearchIcon,
  Notifications as NotificationsIcon,
  Palette as PaletteIcon,
  Menu as MenuIcon,
} from '@mui/icons-material';
import { useNavigate } from 'react-router';
import { useAuthStore as useStoreAuth } from '../features/auth/store/useAuthStore';
import { useQuery } from '@tanstack/react-query';
import { notificationApi } from '../features/notifications/api/notifications';
import { formatDistanceToNow } from 'date-fns';
import { useTheme } from '@mui/material/styles';
import { useThemeStore } from '../store/themeStore';
import type { ThemeType } from '../store/themeStore';

interface HeaderProps {
  onOpenMobileMenu?: () => void;
}

export const Header: React.FC<HeaderProps> = ({ onOpenMobileMenu }) => {
  const theme = useTheme();
  const navigate = useNavigate();
  const isMobile = useMediaQuery('(max-width:767px)');
  const { themeMode, setThemeMode } = useThemeStore();
  const { user, logout } = useStoreAuth();

  const [themeAnchorEl, setThemeAnchorEl] = React.useState<null | HTMLElement>(null);
  const [profileAnchorEl, setProfileAnchorEl] = React.useState<null | HTMLElement>(null);
  const [notifAnchorEl, setNotifAnchorEl] = React.useState<null | HTMLElement>(null);

  const handleOpenThemeMenu = (event: React.MouseEvent<HTMLElement>) => {
    setThemeAnchorEl(event.currentTarget);
  };

  const handleCloseThemeMenu = () => {
    setThemeAnchorEl(null);
  };

  const handleSelectTheme = (mode: ThemeType) => {
    setThemeMode(mode);
    handleCloseThemeMenu();
  };

  const { data: notifData } = useQuery({
    queryKey: ['notifications', 'history'],
    queryFn: () => notificationApi.getHistory(0, 5),
  });

  const unreadCount = notifData?.total || 0;

  const iconButtonSx = {
    width: 38,
    height: 38,
    borderRadius: '8px',
    border: `1px solid ${theme.palette.divider}`,
    backgroundColor: theme.palette.background.paper,
    color: theme.palette.text.secondary,
    '&:hover': {
      backgroundColor: theme.palette.action.hover,
      color: theme.palette.text.primary,
    },
  };

  return (
    <AppBar
      position="sticky"
      sx={{
        height: 64,
        backgroundColor: theme.palette.background.paper,
        color: theme.palette.text.primary,
        boxShadow: 'none',
        borderBottom: `1px solid ${theme.palette.divider}`,
        zIndex: theme.zIndex.appBar,
      }}
    >
      <Toolbar sx={{ minHeight: '64px !important', height: 64, justifyContent: 'space-between', px: { xs: 2, sm: 3 }, gap: 2 }}>
        {/* Left Side: Mobile Menu Button + Search */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flex: 1, minWidth: 0 }}>
          {isMobile && onOpenMobileMenu && (
            <IconButton onClick={onOpenMobileMenu} sx={iconButtonSx} aria-label="Open navigation">
              <MenuIcon fontSize="small" />
            </IconButton>
          )}

          <Box
            sx={{
              display: 'flex',
              alignItems: 'center',
              backgroundColor: theme.palette.mode === 'dark' ? '#1E293B' : '#F5F7FB',
              border: `1px solid ${theme.palette.divider}`,
              borderRadius: '8px',
              px: 1.5,
              height: 38,
              width: { xs: '100%', sm: 320 },
              maxWidth: 360,
              '&:focus-within': {
                borderColor: theme.palette.primary.main,
                backgroundColor: theme.palette.background.paper,
              },
            }}
          >
            <SearchIcon sx={{ color: 'text.secondary', mr: 1, fontSize: 18 }} />
            <InputBase
              placeholder="Search devices, telemetry, alerts..."
              className="header-search-input"
              sx={{ fontSize: '14px', width: '100%', color: 'text.primary' }}
            />
          </Box>
        </Box>

        {/* Right Side: Actions */}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25 }}>
          {/* Theme Palette Toggle */}
          <Tooltip title="Switch Theme">
            <IconButton onClick={handleOpenThemeMenu} sx={iconButtonSx}>
              <PaletteIcon fontSize="small" />
            </IconButton>
          </Tooltip>

          <Menu
            anchorEl={themeAnchorEl}
            open={Boolean(themeAnchorEl)}
            onClose={handleCloseThemeMenu}
            anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
            transformOrigin={{ vertical: 'top', horizontal: 'right' }}
          >
            <MenuItem
              selected={themeMode === 'enterprise-blue' || themeMode === 'light'}
              onClick={() => handleSelectTheme('enterprise-blue')}
            >
              Enterprise Hybrid (Light)
            </MenuItem>
            <MenuItem
              selected={themeMode === 'dark'}
              onClick={() => handleSelectTheme('dark')}
            >
              Dark Mode
            </MenuItem>
          </Menu>

          {/* Notifications */}
          <Tooltip title="Notifications">
            <IconButton onClick={(e) => setNotifAnchorEl(e.currentTarget)} sx={iconButtonSx}>
              <Badge badgeContent={unreadCount} color="error" max={99}>
                <NotificationsIcon fontSize="small" />
              </Badge>
            </IconButton>
          </Tooltip>

          <Menu
            anchorEl={notifAnchorEl}
            open={Boolean(notifAnchorEl)}
            onClose={() => setNotifAnchorEl(null)}
            anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
            transformOrigin={{ vertical: 'top', horizontal: 'right' }}
            slotProps={{ paper: { sx: { width: 350, maxHeight: 400 } } }}
          >
            <Box
              sx={{
                p: 2,
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                borderBottom: 1,
                borderColor: 'divider',
              }}
            >
              <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
                Notifications
              </Typography>
            </Box>
            {notifData?.items?.length ? (
              notifData.items.map((notif) => (
                <MenuItem
                  key={notif.id}
                  sx={{ flexDirection: 'column', alignItems: 'flex-start', py: 1.5, borderBottom: 1, borderColor: 'divider' }}
                  onClick={() => setNotifAnchorEl(null)}
                >
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>
                    {notif.subject}
                  </Typography>
                  <Typography
                    variant="caption"
                    color="text.secondary"
                    sx={{
                      display: '-webkit-box',
                      WebkitLineClamp: 2,
                      WebkitBoxOrient: 'vertical',
                      overflow: 'hidden',
                      whiteSpace: 'normal',
                      mt: 0.5,
                    }}
                  >
                    {notif.body}
                  </Typography>
                  <Typography variant="caption" color="primary" sx={{ mt: 1 }}>
                    {formatDistanceToNow(new Date(notif.created_at), { addSuffix: true })}
                  </Typography>
                </MenuItem>
              ))
            ) : (
              <Box sx={{ p: 3, textAlign: 'center' }}>
                <Typography variant="body2" color="text.secondary">
                  No new notifications
                </Typography>
              </Box>
            )}
          </Menu>

          {/* Profile */}
          <Box
            onClick={(e) => setProfileAnchorEl(e.currentTarget)}
            sx={{
              display: 'flex',
              alignItems: 'center',
              gap: 1.25,
              cursor: 'pointer',
              px: 1.25,
              py: 0.5,
              borderRadius: '8px',
              border: `1px solid ${theme.palette.divider}`,
              backgroundColor: theme.palette.background.paper,
              transition: 'background-color 0.15s ease',
              '&:hover': {
                backgroundColor: theme.palette.action.hover,
              },
            }}
          >
            <Avatar
              alt={user?.first_name || 'User'}
              sx={{
                width: 30,
                height: 30,
                bgcolor: theme.palette.primary.main,
                color: '#FFFFFF',
                fontSize: '12px',
                fontWeight: 600,
              }}
            >
              {user ? `${user.first_name[0]}${user.last_name[0]}` : 'U'}
            </Avatar>
            <Box sx={{ display: { xs: 'none', sm: 'block' } }}>
              <Typography variant="body2" sx={{ fontWeight: 600, fontSize: '13px', color: theme.palette.text.primary, lineHeight: 1.2 }}>
                {user ? `${user.first_name} ${user.last_name}` : 'Unknown User'}
              </Typography>
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', fontSize: '11px', lineHeight: 1.2 }}>
                {user?.role || 'Guest'}
              </Typography>
            </Box>
          </Box>

          <Menu
            anchorEl={profileAnchorEl}
            open={Boolean(profileAnchorEl)}
            onClose={() => setProfileAnchorEl(null)}
            anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
            transformOrigin={{ vertical: 'top', horizontal: 'right' }}
          >
            <MenuItem
              onClick={() => {
                setProfileAnchorEl(null);
                navigate('/profile');
              }}
            >
              My Profile
            </MenuItem>
            <MenuItem
              onClick={() => {
                setProfileAnchorEl(null);
                logout();
                navigate('/login');
              }}
            >
              Logout
            </MenuItem>
          </Menu>
        </Box>
      </Toolbar>
    </AppBar>
  );
};
