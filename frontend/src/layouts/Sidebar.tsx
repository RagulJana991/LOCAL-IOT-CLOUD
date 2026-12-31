import React, { useState } from 'react';
import { NavLink, useNavigate } from 'react-router';
import {
  Box,
  Drawer,
  List,
  ListItem,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Typography,
  Divider,
  Collapse,
  IconButton,
  Tooltip,
  useMediaQuery,
} from '@mui/material';
import {
  Home,
  Sensors,
  Insights,
  NotificationsActive,
  Assessment,
  Business,
  CorporateFare,
  Folder,
  Hub,
  Router,
  Memory,
  SmartToy,
  Visibility,
  Group,
  Security,
  ReceiptLong,
  Settings,
  Person,
  ExitToApp,
  Cloud,
  ExpandMore,
  ExpandLess,
  Circle,
  DeveloperBoard,
  Widgets,
  Tune,
  Psychology,
  ChevronLeft,
  ChevronRight,
  VpnKey,
  History,
  LayersOutlined,
} from '@mui/icons-material';
import { useAuthStore } from '../features/auth/store/useAuthStore';
import { useLiveStatus } from '../features/analytics/hooks/useAnalytics';
import { usePlatformCapabilities } from '../features/platform/hooks/usePlatformCapabilities';
import { isEnrollmentAdmin } from '../features/enrollment/utils/enrollmentUtils';
import { canReadTemplates } from '../features/device-templates/utils/templateFormatting';

export const SIDEBAR_WIDTH = 250;
export const SIDEBAR_COLLAPSED_WIDTH = 72;

interface NavItem {
  text: string;
  path: string;
  icon: React.ReactNode;
}

interface NavGroup {
  id: string;
  title: string;
  items: NavItem[];
}

interface SidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onMobileClose: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onMobileClose,
}) => {
  const user = useAuthStore((state) => state.user);
  const navigate = useNavigate();
  const isMobile = useMediaQuery('(max-width:767px)');
  const effectiveCollapsed = isMobile ? false : collapsed;
  const drawerWidth = effectiveCollapsed ? SIDEBAR_COLLAPSED_WIDTH : SIDEBAR_WIDTH;

  const { data: liveStatus, isLoading: liveStatusLoading, isError: liveStatusError } = useLiveStatus(!!user);
  const {
    data: capabilities,
    isLoading: capabilitiesLoading,
    isError: capabilitiesError,
  } = usePlatformCapabilities(!!user);

  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({
    monitoring: true,
    infrastructure: true,
    aiServices: false,
    administration: false,
  });

  const cloudConnected = !capabilitiesError && Boolean(capabilities?.cloud?.connected);
  const cloudLabel = capabilitiesLoading ? 'Checking...' : cloudConnected ? 'Connected' : 'Disconnected';
  const cloudDotColor = capabilitiesLoading ? '#98A2B3' : cloudConnected ? '#39FF88' : '#FF4545';

  const mqttOnline = !capabilitiesError && Boolean(capabilities?.mqtt?.online);
  const mqttLabel = capabilitiesLoading ? 'Checking...' : mqttOnline ? 'Online' : 'Offline';
  const mqttDotColor = capabilitiesLoading ? '#98A2B3' : mqttOnline ? '#39FF88' : '#FF4545';

  const activeDevicesLabel = liveStatusLoading
    ? '—'
    : liveStatusError
    ? 'N/A'
    : (liveStatus?.online_devices ?? 0).toLocaleString();

  const aiConfigured = !capabilitiesError && Boolean(capabilities?.ai?.configured);
  const aiLicensed = !capabilitiesError && Boolean(capabilities?.ai?.licensed);
  const aiLabel = capabilitiesLoading
    ? 'Checking...'
    : aiConfigured
    ? 'Running'
    : aiLicensed
    ? 'Standby'
    : 'Disabled';
  const aiColor = capabilitiesLoading
    ? '#98A2B3'
    : aiConfigured
    ? '#16A34A'
    : aiLicensed
    ? '#D97706'
    : '#98A2B3';

  const handleToggle = (id: string) => {
    setOpenGroups((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const navGroups: NavGroup[] = [
    {
      id: 'monitoring',
      title: 'Monitoring & Visualization',
      items: [
        { text: 'Dashboard', path: '/', icon: <Home fontSize="small" /> },
        { text: 'Widgets', path: '/widgets', icon: <Widgets fontSize="small" /> },
        { text: 'Telemetry', path: '/telemetry', icon: <Sensors fontSize="small" /> },
        { text: 'Analytics', path: '/analytics', icon: <Insights fontSize="small" /> },
        { text: 'Alerts', path: '/alerts', icon: <NotificationsActive fontSize="small" /> },
        { text: 'Rule Builder', path: '/rules', icon: <Tune fontSize="small" /> },
        { text: 'Reports', path: '/reports', icon: <Assessment fontSize="small" /> },
      ],
    },
    {
      id: 'infrastructure',
      title: 'Infrastructure & Devices',
      items: [
        { text: 'Organizations', path: '/organizations', icon: <Business fontSize="small" /> },
        { text: 'Tenants', path: '/tenants', icon: <CorporateFare fontSize="small" /> },
        { text: 'Projects', path: '/projects', icon: <Folder fontSize="small" /> },
        { text: 'Channels', path: '/channels', icon: <Hub fontSize="small" /> },
        { text: 'Gateways', path: '/gateways', icon: <Router fontSize="small" /> },
        { text: 'Devices', path: '/devices', icon: <DeveloperBoard fontSize="small" /> },
        { text: 'Sensors', path: '/sensors', icon: <Sensors fontSize="small" /> },
        ...(canReadTemplates(user?.role)
          ? [{ text: 'Device Templates', path: '/device-templates', icon: <LayersOutlined fontSize="small" /> }]
          : []),
        ...(isEnrollmentAdmin(user?.role)
          ? [
              { text: 'Enrollment Tokens', path: '/enrollment/tokens', icon: <VpnKey fontSize="small" /> },
              { text: 'Enrollment History', path: '/enrollment/history', icon: <History fontSize="small" /> },
            ]
          : []),
      ],
    },
    {
      id: 'aiServices',
      title: 'AI Services',
      items: [
        { text: 'AI Decision Engine', path: '/ai-engine', icon: <Psychology fontSize="small" /> },
        { text: 'Models', path: '/ai/models', icon: <Memory fontSize="small" /> },
        { text: 'AI Assistant', path: '/ai/assistant', icon: <SmartToy fontSize="small" /> },
        { text: 'Vision', path: '/ai/vision', icon: <Visibility fontSize="small" /> },
      ],
    },
    {
      id: 'administration',
      title: 'Administration',
      items: [
        { text: 'Users', path: '/users', icon: <Group fontSize="small" /> },
        { text: 'Roles', path: '/roles', icon: <Security fontSize="small" /> },
        { text: 'Audit Logs', path: '/audit', icon: <ReceiptLong fontSize="small" /> },
      ],
    },
  ];

  const navItemSx = {
    borderRadius: '8px',
    mx: effectiveCollapsed ? 1 : 1.5,
    my: 0.25,
    minHeight: 40,
    px: effectiveCollapsed ? 1.5 : 1.75,
    justifyContent: effectiveCollapsed ? 'center' : 'flex-start',
    color: '#D0D5DD',
    transition: 'background-color 0.15s ease, color 0.15s ease',
    '&:hover': {
      backgroundColor: '#1D2939',
      color: '#FFFFFF',
      '& .nav-icon': { color: '#FFFFFF' },
    },
    '&.active': {
      backgroundColor: '#253B64',
      color: '#FFFFFF',
      boxShadow: 'inset 3px 0 0 #00E5FF',
      '& .nav-icon': {
        color: '#00E5FF',
        filter: 'drop-shadow(0 0 6px rgba(0, 229, 255, 0.45))',
      },
    },
  };

  const drawerContent = (
    <Box
      sx={{
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        backgroundColor: '#101828',
        color: '#FFFFFF',
        borderRight: '1px solid rgba(255, 255, 255, 0.08)',
      }}
    >
      {/* Brand Header */}
      <Box
        sx={{
          height: 64,
          px: effectiveCollapsed ? 1.5 : 2,
          display: 'flex',
          alignItems: 'center',
          justifyContent: effectiveCollapsed ? 'center' : 'space-between',
          borderBottom: '1px solid rgba(255, 255, 255, 0.08)',
          flexShrink: 0,
        }}
      >
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, minWidth: 0 }}>
          <Box
            sx={{
              width: 34,
              height: 34,
              borderRadius: '8px',
              backgroundColor: '#2563EB',
              boxShadow: '0 0 12px rgba(59, 130, 246, 0.45)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
            }}
          >
            <Cloud sx={{ color: '#FFFFFF', fontSize: 20 }} />
          </Box>
          {!effectiveCollapsed && (
            <Box sx={{ minWidth: 0 }}>
              <Typography
                noWrap
                sx={{
                  color: '#FFFFFF',
                  fontWeight: 700,
                  fontSize: '18px',
                  lineHeight: 1.2,
                  letterSpacing: '-0.02em',
                }}
              >
                Local IoT Cloud
              </Typography>
              <Typography
                noWrap
                sx={{
                  color: '#98A2B3',
                  fontWeight: 500,
                  fontSize: '11px',
                  letterSpacing: '0.04em',
                  textTransform: 'uppercase',
                }}
              >
                {user?.role || 'Super Admin'}
              </Typography>
            </Box>
          )}
        </Box>

        {!isMobile && (
          <Tooltip title={effectiveCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} placement="right">
            <IconButton
              size="small"
              onClick={onToggleCollapse}
              sx={{
                color: '#98A2B3',
                ml: effectiveCollapsed ? 0 : 0.5,
                '&:hover': { color: '#FFFFFF', backgroundColor: '#1D2939' },
              }}
            >
              {effectiveCollapsed ? <ChevronRight fontSize="small" /> : <ChevronLeft fontSize="small" />}
            </IconButton>
          </Tooltip>
        )}
      </Box>

      {/* Live Infrastructure Status Summary (Expanded only) */}
      {!effectiveCollapsed && (
        <Box sx={{ px: 2, pt: 2, pb: 1.5, flexShrink: 0 }}>
          <Box
            sx={{
              backgroundColor: '#1D2939',
              borderRadius: '10px',
              border: '1px solid rgba(255, 255, 255, 0.08)',
              p: 1.5,
              display: 'flex',
              flexDirection: 'column',
              gap: 0.75,
            }}
          >
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <Typography sx={{ color: '#98A2B3', fontSize: '12px', fontWeight: 400 }}>Cloud</Typography>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                <Circle
                  sx={{
                    color: cloudDotColor,
                    fontSize: 7,
                    filter: cloudConnected ? 'drop-shadow(0 0 5px #39FF88)' : undefined,
                  }}
                />
                <Typography sx={{ color: '#F9FAFB', fontSize: '12px', fontWeight: 500 }}>{cloudLabel}</Typography>
              </Box>
            </Box>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <Typography sx={{ color: '#98A2B3', fontSize: '12px', fontWeight: 400 }}>MQTT Broker</Typography>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                <Circle
                  sx={{
                    color: mqttDotColor,
                    fontSize: 7,
                    filter: mqttOnline ? 'drop-shadow(0 0 5px #39FF88)' : undefined,
                  }}
                />
                <Typography sx={{ color: '#F9FAFB', fontSize: '12px', fontWeight: 500 }}>{mqttLabel}</Typography>
              </Box>
            </Box>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <Typography sx={{ color: '#98A2B3', fontSize: '12px', fontWeight: 400 }}>Online Devices</Typography>
              <Typography
                sx={{
                  color: '#00E5FF',
                  textShadow: '0 0 8px rgba(0, 229, 255, 0.45)',
                  fontFamily: '"IBM Plex Mono", monospace',
                  fontSize: '12px',
                  fontWeight: 400,
                }}
              >
                {activeDevicesLabel}
              </Typography>
            </Box>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <Typography sx={{ color: '#98A2B3', fontSize: '12px', fontWeight: 400 }}>AI Engine</Typography>
              <Typography sx={{ color: aiColor, fontSize: '12px', fontWeight: 500 }}>{aiLabel}</Typography>
            </Box>
          </Box>
        </Box>
      )}

      {/* Scrollable Navigation Groups */}
      <Box
        sx={{
          flex: 1,
          overflowY: 'auto',
          overflowX: 'hidden',
          py: 1,
          '&::-webkit-scrollbar': { width: '5px' },
          '&::-webkit-scrollbar-thumb': { background: 'rgba(255,255,255,0.14)', borderRadius: '4px' },
        }}
      >
        <List disablePadding>
          {navGroups.map((group, groupIdx) => {
            const isGroupExpanded = effectiveCollapsed ? true : openGroups[group.id];
            return (
              <React.Fragment key={group.id}>
                {groupIdx > 0 && (
                  <Divider sx={{ borderColor: 'rgba(255, 255, 255, 0.08)', my: 1, mx: effectiveCollapsed ? 1.5 : 2 }} />
                )}

                {!effectiveCollapsed && (
                  <ListItemButton
                    onClick={() => handleToggle(group.id)}
                    disableRipple
                    sx={{
                      px: 2,
                      py: 0.75,
                      mx: 1,
                      borderRadius: '6px',
                      '&:hover': { backgroundColor: 'rgba(255, 255, 255, 0.04)' },
                    }}
                  >
                    <ListItemText
                      primary={
                        <Typography
                          sx={{
                            fontSize: '11px',
                            fontWeight: 600,
                            color: '#98A2B3',
                            textTransform: 'uppercase',
                            letterSpacing: '0.06em',
                          }}
                        >
                          {group.title}
                        </Typography>
                      }
                    />
                    {openGroups[group.id] ? (
                      <ExpandLess sx={{ color: '#98A2B3', fontSize: 16 }} />
                    ) : (
                      <ExpandMore sx={{ color: '#98A2B3', fontSize: 16 }} />
                    )}
                  </ListItemButton>
                )}

                <Collapse in={isGroupExpanded} timeout={180} unmountOnExit>
                  <List component="div" disablePadding>
                    {group.items.map((item) => {
                      const linkButton = (
                        <ListItemButton
                          component={NavLink}
                          to={item.path}
                          end={item.path === '/'}
                          onClick={isMobile ? onMobileClose : undefined}
                          sx={navItemSx}
                        >
                          <ListItemIcon
                            className="nav-icon"
                            sx={{
                              color: '#98A2B3',
                              minWidth: effectiveCollapsed ? 0 : 32,
                              justifyContent: 'center',
                            }}
                          >
                            {item.icon}
                          </ListItemIcon>
                          {!effectiveCollapsed && (
                            <ListItemText
                              primary={
                                <Typography
                                  noWrap
                                  sx={{
                                    fontSize: '14px',
                                    fontWeight: 500,
                                    color: 'inherit',
                                    lineHeight: 1.3,
                                  }}
                                >
                                  {item.text}
                                </Typography>
                              }
                            />
                          )}
                        </ListItemButton>
                      );

                      return (
                        <ListItem key={item.text} disablePadding>
                          {effectiveCollapsed ? (
                            <Tooltip title={item.text} placement="right">
                              <Box sx={{ width: '100%' }}>{linkButton}</Box>
                            </Tooltip>
                          ) : (
                            linkButton
                          )}
                        </ListItem>
                      );
                    })}
                  </List>
                </Collapse>
              </React.Fragment>
            );
          })}
        </List>
      </Box>

      {/* Footer Quick Links */}
      <Box
        sx={{
          flexShrink: 0,
          py: 1.25,
          borderTop: '1px solid rgba(255, 255, 255, 0.08)',
          backgroundColor: '#0C1320',
        }}
      >
        <List disablePadding>
          <ListItem disablePadding>
            <Tooltip title={effectiveCollapsed ? 'Settings' : ''} placement="right">
              <ListItemButton
                component={NavLink}
                to="/settings"
                onClick={isMobile ? onMobileClose : undefined}
                sx={navItemSx}
              >
                <ListItemIcon
                  className="nav-icon"
                  sx={{ color: '#98A2B3', minWidth: effectiveCollapsed ? 0 : 32, justifyContent: 'center' }}
                >
                  <Settings fontSize="small" />
                </ListItemIcon>
                {!effectiveCollapsed && (
                  <ListItemText primary={<Typography sx={{ fontSize: '14px', fontWeight: 500 }}>Settings</Typography>} />
                )}
              </ListItemButton>
            </Tooltip>
          </ListItem>

          <ListItem disablePadding>
            <Tooltip title={effectiveCollapsed ? 'Profile' : ''} placement="right">
              <ListItemButton
                component={NavLink}
                to="/profile"
                onClick={isMobile ? onMobileClose : undefined}
                sx={navItemSx}
              >
                <ListItemIcon
                  className="nav-icon"
                  sx={{ color: '#98A2B3', minWidth: effectiveCollapsed ? 0 : 32, justifyContent: 'center' }}
                >
                  <Person fontSize="small" />
                </ListItemIcon>
                {!effectiveCollapsed && (
                  <ListItemText primary={<Typography sx={{ fontSize: '14px', fontWeight: 500 }}>Profile</Typography>} />
                )}
              </ListItemButton>
            </Tooltip>
          </ListItem>

          <ListItem disablePadding>
            <Tooltip title={effectiveCollapsed ? 'Logout' : ''} placement="right">
              <ListItemButton
                onClick={() => {
                  useAuthStore.getState().logout();
                  if (isMobile) onMobileClose();
                  navigate('/login');
                }}
                sx={{
                  ...navItemSx,
                  mt: 0.5,
                  color: '#FCA5A5',
                  '&:hover': {
                    backgroundColor: 'rgba(220, 38, 38, 0.16)',
                    color: '#FECACA',
                    '& .nav-icon': { color: '#FECACA' },
                  },
                }}
              >
                <ListItemIcon
                  className="nav-icon"
                  sx={{ color: '#F87171', minWidth: effectiveCollapsed ? 0 : 32, justifyContent: 'center' }}
                >
                  <ExitToApp fontSize="small" />
                </ListItemIcon>
                {!effectiveCollapsed && (
                  <ListItemText primary={<Typography sx={{ fontSize: '14px', fontWeight: 500 }}>Logout</Typography>} />
                )}
              </ListItemButton>
            </Tooltip>
          </ListItem>
        </List>
      </Box>
    </Box>
  );

  if (isMobile) {
    return (
      <Drawer
        variant="temporary"
        open={mobileOpen}
        onClose={onMobileClose}
        ModalProps={{ keepMounted: true }}
        sx={{
          [`& .MuiDrawer-paper`]: {
            width: SIDEBAR_WIDTH,
            boxSizing: 'border-box',
            border: 'none',
            borderRadius: 0,
            backgroundColor: '#101828',
            color: '#FFFFFF',
          },
        }}
      >
        {drawerContent}
      </Drawer>
    );
  }

  return (
    <Drawer
      variant="permanent"
      sx={{
        width: drawerWidth,
        flexShrink: 0,
        transition: 'width 0.2s ease',
        [`& .MuiDrawer-paper`]: {
          width: drawerWidth,
          boxSizing: 'border-box',
          border: 'none',
          borderRadius: 0,
          backgroundColor: '#101828',
          color: '#FFFFFF',
          transition: 'width 0.2s ease',
          overflowX: 'hidden',
        },
      }}
    >
      {drawerContent}
    </Drawer>
  );
};
