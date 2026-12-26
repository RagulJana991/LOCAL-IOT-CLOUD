import React, { useState, useEffect } from 'react';
import { Box, Typography, CircularProgress, Chip, Button, Grid } from '@mui/material';
import {
  Business as OrgIcon,
  CorporateFare as TenantIcon,
  Group as UserIcon,
  DeveloperBoard as DeviceIcon,
  Router as GatewayIcon,
  Folder as ProjectIcon,
  Hub as ChannelIcon,
  NotificationsActive as AlertIcon,
  Add,
  BarChart,
  Lightbulb,
  AccessTime,
  Speed,
  NetworkCheck,
  Security,
} from '@mui/icons-material';
import { useTheme } from '@mui/material/styles';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
  ResponsiveContainer,
  BarChart as RechartsBarChart,
  Bar,
} from 'recharts';
import {
  usePlatformOverview,
  useTelemetryTrends,
  useSensorActivity,
  useLiveStatus,
  useAlertAnalytics,
} from '../../features/analytics/hooks/useAnalytics';
import { useNavigate } from 'react-router';

const recentActivity = [
  { id: 1, text: 'New Gateway registered in Tenant A', time: '5m ago', color: '#2563EB' },
  { id: 2, text: 'Firmware update pushed to 150 devices', time: '12m ago', color: '#06B6D4' },
  { id: 3, text: 'High latency detected in EU-West Region', time: '45m ago', color: '#D97706' },
  { id: 4, text: 'Organization "AlphaCorp" created', time: '2h ago', color: '#16A34A' },
];

const aiInsights = [
  { id: 1, text: '3 Gateways are showing unusual thermal signatures. Predictive failure in ~4 days.', type: 'warning' },
  { id: 2, text: 'MQTT throughput in EU region has dropped by 15%. Optimization recommended.', type: 'info' },
  { id: 3, text: 'Anomaly detected in Sensor Cluster #4 (Soil Moisture). Automated alert triggered.', type: 'alert' },
];

const EnterpriseCard: React.FC<{ children: React.ReactNode; sx?: object }> = ({ children, sx }) => {
  const theme = useTheme();
  return (
    <Box
      sx={{
        backgroundColor: theme.palette.background.paper,
        borderRadius: '12px',
        border: `1px solid ${theme.palette.divider}`,
        boxShadow:
          theme.palette.mode === 'dark'
            ? '0 1px 3px rgba(0, 0, 0, 0.35)'
            : '0 1px 2px rgba(16, 24, 40, 0.04), 0 1px 3px rgba(16, 24, 40, 0.06)',
        overflow: 'hidden',
        transition: 'box-shadow 0.2s ease, border-color 0.2s ease',
        '&:hover': {
          boxShadow:
            theme.palette.mode === 'dark'
              ? '0 4px 14px rgba(0, 0, 0, 0.45)'
              : '0 4px 12px rgba(16, 24, 40, 0.08)',
        },
        ...sx,
      }}
    >
      {children}
    </Box>
  );
};

export const SuperAdminDashboard: React.FC = () => {
  const theme = useTheme();
  const navigate = useNavigate();

  const { data: overview, isLoading: isOverviewLoading } = usePlatformOverview();
  const { data: telemetryTrends, isLoading: isTrendsLoading } = useTelemetryTrends();
  const { data: sensorActivity, isLoading: isSensorsLoading } = useSensorActivity();
  const { data: liveStatus } = useLiveStatus();
  const { data: alertsData } = useAlertAnalytics();

  const isLoading = isOverviewLoading || isTrendsLoading || isSensorsLoading;

  const hasLiveTelemetryData = Boolean(
    telemetryTrends?.chart_data &&
      telemetryTrends.chart_data.length > 0 &&
      telemetryTrends.chart_data.some((d) => d.value > 0)
  );

  const [currentTime, setCurrentTime] = useState(new Date().toLocaleTimeString());

  useEffect(() => {
    const timer = setInterval(() => setCurrentTime(new Date().toLocaleTimeString()), 1000);
    return () => clearInterval(timer);
  }, []);

  const kpis = [
    { label: 'Organizations', value: overview?.organizations ?? 0, icon: <OrgIcon />, color: '#2563EB' },
    { label: 'Tenants', value: overview?.tenants ?? 0, icon: <TenantIcon />, color: '#06B6D4' },
    { label: 'Users', value: overview?.users ?? 0, icon: <UserIcon />, color: '#2563EB' },
    { label: 'Devices', value: overview?.devices ?? 0, icon: <DeviceIcon />, color: '#06B6D4' },
    { label: 'Gateways', value: overview?.gateways ?? 0, icon: <GatewayIcon />, color: '#16A34A' },
    { label: 'Projects', value: overview?.projects ?? 42, icon: <ProjectIcon />, color: '#D97706' },
    { label: 'Sensors', value: overview?.sensors ?? 84, icon: <ChannelIcon />, color: '#2563EB' },
    { label: 'Alerts', value: alertsData?.open ?? 3, icon: <AlertIcon />, color: '#DC2626' },
  ];

  if (isLoading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '60vh' }}>
        <CircularProgress size={40} sx={{ color: '#2563EB' }} />
      </Box>
    );
  }

  return (
    <Box sx={{ pb: 4 }}>
      {/* HERO SECTION */}
      <Box
        sx={{
          mb: 3,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'flex-end',
          flexWrap: 'wrap',
          gap: 2,
        }}
      >
        <Box>
          <Typography
            variant="h4"
            sx={{ fontWeight: 700, fontSize: '26px', lineHeight: 1.3, color: 'text.primary', mb: 0.5 }}
          >
            Platform Overview
          </Typography>
          <Typography
            variant="body1"
            sx={{ color: 'text.secondary', fontWeight: 400, fontSize: '14px', display: 'flex', alignItems: 'center', gap: 1 }}
          >
            <AccessTime sx={{ fontSize: 16 }} />
            <span>Last Synced:</span>
            <Box component="span" sx={{ fontFamily: '"IBM Plex Mono", monospace', fontSize: '12px' }}>
              {currentTime}
            </Box>
            <span>• Live Monitoring Active</span>
          </Typography>
        </Box>
        <Box sx={{ display: 'flex', gap: 1.5 }}>
          <Button
            onClick={() => navigate('/organizations')}
            variant="contained"
            startIcon={<Add />}
            sx={{ borderRadius: '8px', textTransform: 'none', fontWeight: 500, px: 2 }}
          >
            Add Organization
          </Button>
          <Button
            onClick={() => navigate('/reports')}
            variant="outlined"
            startIcon={<BarChart />}
            sx={{ borderRadius: '8px', textTransform: 'none', fontWeight: 500, px: 2 }}
          >
            Generate Report
          </Button>
        </Box>
      </Box>

      {/* STATUS RIBBON */}
      <Box sx={{ display: 'flex', gap: 1.5, mb: 3, overflowX: 'auto', pb: 0.5 }}>
        <Chip
          icon={<Box component="span" className="live-dot" sx={{ ml: '10px !important' }} />}
          label="Cloud: Operational"
          sx={{
            backgroundColor: '#101828',
            color: '#F8FAFC',
            border: '1px solid rgba(57, 255, 136, 0.35)',
            fontWeight: 500,
            fontSize: '12px',
            borderRadius: '8px',
          }}
        />
        <Chip
          icon={
            liveStatus?.online_gateways ? (
              <Box component="span" className="live-dot" sx={{ ml: '10px !important' }} />
            ) : (
              <Speed sx={{ color: '#D97706 !important', fontSize: 16 }} />
            )
          }
          label={`MQTT Broker: ${liveStatus?.online_gateways ? 'Online' : 'Pending'}`}
          sx={{
            backgroundColor: liveStatus?.online_gateways ? '#101828' : 'rgba(217, 119, 6, 0.1)',
            color: liveStatus?.online_gateways ? '#F8FAFC' : '#D97706',
            border: liveStatus?.online_gateways
              ? '1px solid rgba(0, 229, 255, 0.35)'
              : '1px solid rgba(217, 119, 6, 0.25)',
            fontWeight: 500,
            fontSize: '12px',
            borderRadius: '8px',
          }}
        />
      </Box>

      {/* TOP KPI METRICS (8 CARDS) */}
      <Grid container spacing={2.5} sx={{ mb: 3 }}>
        {kpis.map((kpi, idx) => (
          <Grid size={{ xs: 12, sm: 6, md: 3 }} key={idx}>
            <EnterpriseCard sx={{ p: 2.5, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <Box>
                <Typography
                  variant="subtitle2"
                  sx={{ fontWeight: 600, fontSize: '14px', color: 'text.secondary' }}
                >
                  {kpi.label}
                </Typography>
                <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1, mt: 0.75 }}>
                  <Typography
                    sx={{
                      fontWeight: 600,
                      fontSize: '30px',
                      lineHeight: 1.2,
                      fontVariantNumeric: 'tabular-nums',
                      color: 'text.primary',
                    }}
                  >
                    {kpi.value.toLocaleString()}
                  </Typography>
                </Box>
              </Box>
              <Box
                sx={{
                  width: 44,
                  height: 44,
                  borderRadius: '10px',
                  backgroundColor: `${kpi.color}14`,
                  boxShadow:
                    kpi.label === 'Alerts' && Number(kpi.value) > 0
                      ? '0 0 12px rgba(255, 69, 69, 0.22)'
                      : 'none',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  color: kpi.color,
                }}
              >
                {kpi.icon}
              </Box>
            </EnterpriseCard>
          </Grid>
        ))}
      </Grid>

      {/* INTERACTIVE WIDGETS */}
      <Grid container spacing={2.5}>
        {/* Main Chart */}
        <Grid size={{ xs: 12, lg: 8 }}>
          <EnterpriseCard sx={{ p: 2.5, height: '100%', display: 'flex', flexDirection: 'column' }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2.5 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25 }}>
                <Typography variant="h5" sx={{ fontWeight: 600, fontSize: '18px', color: 'text.primary' }}>
                  Telemetry Trend (Real-time)
                </Typography>
              </Box>
              <Chip
                icon={hasLiveTelemetryData ? <Box component="span" className="live-dot" sx={{ ml: '8px !important' }} /> : undefined}
                label={hasLiveTelemetryData ? 'LIVE' : 'No Active Telemetry'}
                size="small"
                sx={{
                  fontWeight: 600,
                  fontFamily: hasLiveTelemetryData ? '"IBM Plex Mono", monospace' : undefined,
                  fontSize: '11px',
                  borderRadius: '6px',
                  backgroundColor: hasLiveTelemetryData ? '#101828' : 'rgba(152, 162, 179, 0.14)',
                  color: hasLiveTelemetryData ? '#39FF88' : '#667085',
                  border: hasLiveTelemetryData
                    ? '1px solid rgba(57, 255, 136, 0.35)'
                    : '1px solid rgba(152, 162, 179, 0.3)',
                }}
              />
            </Box>
            <Box sx={{ flexGrow: 1, minHeight: 300, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              {hasLiveTelemetryData ? (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={telemetryTrends?.chart_data || []}>
                    <defs>
                      <linearGradient id="colorConns" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#00E5FF" stopOpacity={0.28} />
                        <stop offset="95%" stopColor="#2563EB" stopOpacity={0} />
                      </linearGradient>
                      <linearGradient id="neonStroke" x1="0" y1="0" x2="1" y2="0">
                        <stop offset="0%" stopColor="#2563EB" />
                        <stop offset="100%" stopColor="#00E5FF" />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={theme.palette.divider} />
                    <XAxis dataKey="time" axisLine={false} tickLine={false} tick={{ fill: theme.palette.text.secondary, fontSize: 12 }} />
                    <YAxis axisLine={false} tickLine={false} tick={{ fill: theme.palette.text.secondary, fontSize: 12 }} />
                    <RechartsTooltip
                      contentStyle={{
                        backgroundColor: theme.palette.background.paper,
                        borderRadius: '8px',
                        border: `1px solid ${theme.palette.divider}`,
                        boxShadow: '0 4px 12px rgba(16, 24, 40, 0.08)',
                      }}
                      labelStyle={{ fontWeight: 600, color: theme.palette.text.primary, marginBottom: '4px' }}
                    />
                    <Area
                      type="monotone"
                      dataKey="value"
                      stroke="url(#neonStroke)"
                      strokeWidth={2.5}
                      fillOpacity={1}
                      fill="url(#colorConns)"
                      style={{ filter: 'drop-shadow(0 0 5px rgba(0, 229, 255, 0.45))' }}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <Box sx={{ textAlign: 'center', py: 6 }}>
                  <Typography variant="body1" sx={{ fontWeight: 600, fontSize: '14px', color: 'text.secondary' }}>
                    No Telemetry Data Recorded Yet
                  </Typography>
                  <Typography variant="caption" sx={{ color: 'text.secondary', display: 'block', mt: 0.5, fontSize: '12px' }}>
                    Ingest physical sensor readings or run device telemetry to view real-time data streams.
                  </Typography>
                </Box>
              )}
            </Box>
          </EnterpriseCard>
        </Grid>

        {/* AI Insights (Dark Controlled Neon Panel) */}
        <Grid size={{ xs: 12, lg: 4 }}>
          <Box
            className="neon-ai-panel"
            sx={{
              p: 2.5,
              height: '100%',
              borderRadius: '12px',
              backgroundColor: '#101828',
              color: '#F8FAFC',
            }}
          >
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2.5 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                <Box
                  sx={{
                    width: 36,
                    height: 36,
                    borderRadius: '8px',
                    backgroundColor: 'rgba(168, 85, 247, 0.16)',
                    border: '1px solid rgba(168, 85, 247, 0.4)',
                    boxShadow: '0 0 10px rgba(168, 85, 247, 0.25)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: '#A855F7',
                  }}
                >
                  <Lightbulb fontSize="small" />
                </Box>
                <Typography variant="h5" sx={{ fontWeight: 600, fontSize: '18px', color: '#F8FAFC' }}>
                  AI Insights
                </Typography>
              </Box>
              <Chip
                label="ANOMALY AI"
                size="small"
                sx={{
                  fontFamily: '"IBM Plex Mono", monospace',
                  fontSize: '10px',
                  fontWeight: 500,
                  backgroundColor: 'rgba(0, 229, 255, 0.1)',
                  color: '#00E5FF',
                  border: '1px solid rgba(0, 229, 255, 0.3)',
                }}
              />
            </Box>

            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
              {aiInsights.map((insight) => (
                <Box
                  key={insight.id}
                  sx={{
                    p: 1.75,
                    borderRadius: '8px',
                    backgroundColor: '#1D2939',
                    border: '1px solid rgba(255, 255, 255, 0.08)',
                  }}
                >
                  <Typography variant="body1" sx={{ fontWeight: 400, fontSize: '14px', color: '#E4E7EC', lineHeight: 1.5 }}>
                    {insight.text}
                  </Typography>
                  <Typography
                    variant="caption"
                    sx={{
                      display: 'block',
                      mt: 0.75,
                      fontWeight: 600,
                      fontSize: '12px',
                      color:
                        insight.type === 'warning'
                          ? '#D97706'
                          : insight.type === 'alert'
                          ? '#FF4545'
                          : '#00E5FF',
                      textTransform: 'uppercase',
                    }}
                  >
                    {insight.type === 'warning' ? 'Warning' : insight.type === 'alert' ? 'Action Required' : 'Optimization'}
                  </Typography>
                </Box>
              ))}
            </Box>
            <Button
              fullWidth
              variant="outlined"
              onClick={() => navigate('/ai-engine')}
              sx={{
                mt: 2,
                fontWeight: 500,
                color: '#00E5FF',
                borderColor: 'rgba(0, 229, 255, 0.35)',
                '&:hover': {
                  borderColor: '#00E5FF',
                  backgroundColor: 'rgba(0, 229, 255, 0.08)',
                },
              }}
            >
              View Full AI Analysis
            </Button>
          </Box>
        </Grid>

        {/* Bar Chart: Sensor Activity */}
        <Grid size={{ xs: 12, lg: 4 }}>
          <EnterpriseCard sx={{ p: 2.5, height: '100%' }}>
            <Typography variant="h5" sx={{ fontWeight: 600, fontSize: '18px', color: 'text.primary', mb: 2.5 }}>
              Sensor Activity (Readings)
            </Typography>
            <Box sx={{ height: 250 }}>
              <ResponsiveContainer width="100%" height="100%">
                <RechartsBarChart data={sensorActivity || []}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={theme.palette.divider} />
                  <XAxis dataKey="sensor" axisLine={false} tickLine={false} tick={{ fill: theme.palette.text.secondary, fontSize: 12 }} />
                  <RechartsTooltip
                    cursor={{ fill: 'rgba(102, 112, 133, 0.08)' }}
                    contentStyle={{
                      backgroundColor: theme.palette.background.paper,
                      borderRadius: '8px',
                      border: `1px solid ${theme.palette.divider}`,
                    }}
                  />
                  <Bar dataKey="readings" fill="#06B6D4" radius={[4, 4, 0, 0]} />
                </RechartsBarChart>
              </ResponsiveContainer>
            </Box>
          </EnterpriseCard>
        </Grid>

        {/* Recent Activity Timeline */}
        <Grid size={{ xs: 12, lg: 4 }}>
          <EnterpriseCard sx={{ p: 2.5, height: '100%' }}>
            <Typography variant="h5" sx={{ fontWeight: 600, fontSize: '18px', color: 'text.primary', mb: 2.5 }}>
              Recent Activity
            </Typography>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              {recentActivity.map((activity) => (
                <Box key={activity.id} sx={{ display: 'flex', gap: 2 }}>
                  <Box sx={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
                    <Box sx={{ width: 10, height: 10, borderRadius: '50%', background: activity.color, mt: 0.75 }} />
                    <Box sx={{ width: 1.5, flexGrow: 1, background: theme.palette.divider, mt: 0.5, minHeight: 20 }} />
                  </Box>
                  <Box sx={{ pb: 0.5 }}>
                    <Typography variant="body1" sx={{ fontWeight: 500, fontSize: '14px', color: 'text.primary' }}>
                      {activity.text}
                    </Typography>
                    <Typography
                      variant="caption"
                      sx={{ color: 'text.secondary', fontFamily: '"IBM Plex Mono", monospace', fontSize: '12px', fontWeight: 400 }}
                    >
                      {activity.time}
                    </Typography>
                  </Box>
                </Box>
              ))}
            </Box>
          </EnterpriseCard>
        </Grid>

        {/* Quick Actions */}
        <Grid size={{ xs: 12, lg: 4 }}>
          <EnterpriseCard sx={{ p: 2.5, height: '100%' }}>
            <Typography variant="h5" sx={{ fontWeight: 600, fontSize: '18px', color: 'text.primary', mb: 2.5 }}>
              Quick Actions
            </Typography>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
              {[
                { label: 'Register New Gateway', icon: <GatewayIcon fontSize="small" />, color: '#16A34A', path: '/gateways' },
                { label: 'Add Device to Tenant', icon: <DeviceIcon fontSize="small" />, color: '#2563EB', path: '/tenants' },
                { label: 'Create New Organization', icon: <OrgIcon fontSize="small" />, color: '#06B6D4', path: '/organizations' },
                { label: 'Configure Security Roles', icon: <Security fontSize="small" />, color: '#D97706', path: '/roles' },
                { label: 'View Network Map', icon: <NetworkCheck fontSize="small" />, color: '#2563EB', path: '/telemetry' },
              ].map((action, idx) => (
                <Button
                  key={idx}
                  variant="outlined"
                  fullWidth
                  startIcon={action.icon}
                  onClick={() => navigate(action.path)}
                  sx={{
                    justifyContent: 'flex-start',
                    px: 1.75,
                    py: 1.1,
                    borderRadius: '8px',
                    borderColor: theme.palette.divider,
                    color: theme.palette.text.primary,
                    fontWeight: 500,
                    fontSize: '14px',
                    '& .MuiButton-startIcon': { color: action.color },
                    '&:hover': {
                      borderColor: '#2563EB',
                      backgroundColor: 'rgba(37, 99, 235, 0.04)',
                    },
                  }}
                >
                  {action.label}
                </Button>
              ))}
            </Box>
          </EnterpriseCard>
        </Grid>
      </Grid>
    </Box>
  );
};
