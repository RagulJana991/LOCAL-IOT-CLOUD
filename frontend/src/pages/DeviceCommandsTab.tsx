import React, { useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  CardHeader,
  Chip,
  CircularProgress,
  Divider,
  FormControlLabel,
  Grid,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@mui/material';
import { Play, Pause, RotateCcw, Bug, SlidersHorizontal, Timer } from 'lucide-react';
import dayjs from 'dayjs';
import { useIssueCommandMutation, useCommandHistoryQuery } from '../features/commands/hooks/useCommands';
import {
  useDeviceCapabilitiesQuery,
  useDeviceDetailsQuery,
} from '../features/devices/hooks/useDevices';
import { CommandStatusChip } from '../components/CommandStatusChip';

interface DeviceCommandsTabProps {
  deviceId: string;
}

export const DeviceCommandsTab: React.FC<DeviceCommandsTabProps> = ({ deviceId }) => {
  const { data: device } = useDeviceDetailsQuery(deviceId);
  const { data: capData, isLoading: isCapsLoading } = useDeviceCapabilitiesQuery(deviceId);
  const { data: commands, isLoading: isHistoryLoading } = useCommandHistoryQuery(deviceId);
  const issueCommand = useIssueCommandMutation(deviceId);

  const [interval, setIntervalVal] = useState<string>('5');
  const [relayOn, setRelayOn] = useState<boolean>(false);
  const [faultCode, setFaultCode] = useState<string>('NOZZLE_OVERHEAT');

  const supportedKeys = useMemo(() => {
    const keys = new Set<string>();
    (capData?.capabilities || []).forEach((c) => {
      if (c.supported) {
        keys.add(c.capability_key.toUpperCase());
      }
    });
    return keys;
  }, [capData]);

  const hasAny = (keys: string[]) => keys.some((k) => supportedKeys.has(k));

  const handleQuickCommand = (type: string, payload?: Record<string, any>) => {
    issueCommand.mutate({ command_type: type, payload });
  };

  const handleRelayChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const newState = e.target.checked;
    setRelayOn(newState);
    issueCommand.mutate({
      command_type: 'RELAY_SET',
      payload: { relay: 1, state: newState ? 'ON' : 'OFF' },
    });
  };

  const handleSendInterval = (commandType: 'SET_INTERVAL' | 'SET_SAMPLING_INTERVAL') => {
    issueCommand.mutate({
      command_type: commandType,
      payload: { interval_sec: parseInt(interval, 10) || 5 },
    });
  };

  if (isCapsLoading) {
    return (
      <Box sx={{ p: 4, display: 'flex', justifyContent: 'center' }}>
        <CircularProgress />
      </Box>
    );
  }

  return (
    <Box>
      <Grid container spacing={3}>
        {/* Declared Capabilities Header */}
        <Grid size={{ xs: 12 }}>
          <Card variant="outlined">
            <CardContent sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: 2 }}>
              <Box>
                <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>
                  Capability-Based Command Controls
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  Classification: {device?.device_category || 'UNCLASSIFIED'} · Management: {device?.management_method || 'MANUAL'} · Only operations advertised as supported for this device are enabled.
                </Typography>
              </Box>
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
                {Array.from(supportedKeys).length > 0 ? (
                  Array.from(supportedKeys).map((k) => (
                    <Chip key={k} label={k} size="small" color="primary" variant="outlined" />
                  ))
                ) : (
                  <Chip label="No Declared Capabilities" size="small" color="warning" />
                )}
              </Box>
            </CardContent>
          </Card>
        </Grid>

        {/* Empty Capabilities Guard (never render fake unsupported controls) */}
        {supportedKeys.size === 0 && (
          <Grid size={{ xs: 12 }}>
            <Alert severity="info">
              No command capabilities are declared for this device. Sensor-only or unprovisioned devices do not expose relay, restart, or fault-injection controls unless supported capabilities are registered.
            </Alert>
          </Grid>
        )}

        {/* Virtual / VES Simulation Controls */}
        {hasAny([
          'START_SIMULATION',
          'PAUSE_SIMULATION',
          'RESTART_SIMULATION',
          'INJECT_FAULT',
          'CONFIGURE_SENSOR_PROFILES',
        ]) && (
          <Grid size={{ xs: 12, md: 6 }}>
            <Card variant="outlined">
              <CardHeader title="Virtual Simulation Controls" subheader="Advertised VES simulation operations" />
              <Divider />
              <CardContent>
                <Grid container spacing={1.5}>
                  {supportedKeys.has('START_SIMULATION') && (
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <Button
                        variant="contained"
                        color="primary"
                        fullWidth
                        startIcon={<Play size={16} />}
                        onClick={() => handleQuickCommand('START_SIMULATION')}
                        disabled={issueCommand.isPending}
                      >
                        Start Simulation
                      </Button>
                    </Grid>
                  )}
                  {supportedKeys.has('PAUSE_SIMULATION') && (
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <Button
                        variant="outlined"
                        color="warning"
                        fullWidth
                        startIcon={<Pause size={16} />}
                        onClick={() => handleQuickCommand('PAUSE_SIMULATION')}
                        disabled={issueCommand.isPending}
                      >
                        Pause Simulation
                      </Button>
                    </Grid>
                  )}
                  {supportedKeys.has('RESTART_SIMULATION') && (
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <Button
                        variant="outlined"
                        fullWidth
                        startIcon={<RotateCcw size={16} />}
                        onClick={() => handleQuickCommand('RESTART_SIMULATION')}
                        disabled={issueCommand.isPending}
                      >
                        Restart Simulation
                      </Button>
                    </Grid>
                  )}
                  {supportedKeys.has('CONFIGURE_SENSOR_PROFILES') && (
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <Button
                        variant="outlined"
                        color="info"
                        fullWidth
                        startIcon={<SlidersHorizontal size={16} />}
                        onClick={() =>
                          handleQuickCommand('CONFIGURE_SENSOR_PROFILES', {
                            profile: 'nominal',
                          })
                        }
                        disabled={issueCommand.isPending}
                      >
                        Configure Sensor Profiles
                      </Button>
                    </Grid>
                  )}
                  {supportedKeys.has('INJECT_FAULT') && (
                    <Grid size={{ xs: 12 }}>
                      <Box sx={{ display: 'flex', gap: 1, pt: 1 }}>
                        <TextField
                          size="small"
                          label="Fault Code"
                          value={faultCode}
                          onChange={(e) => setFaultCode(e.target.value)}
                          sx={{ flex: 1 }}
                        />
                        <Button
                          variant="contained"
                          color="error"
                          startIcon={<Bug size={16} />}
                          onClick={() =>
                            handleQuickCommand('INJECT_FAULT', { fault_code: faultCode, duration_sec: 15 })
                          }
                          disabled={issueCommand.isPending}
                        >
                          Inject Fault
                        </Button>
                      </Box>
                    </Grid>
                  )}
                </Grid>
              </CardContent>
            </Card>
          </Grid>
        )}

        {/* Physical Device Quick Commands */}
        {hasAny(['RESTART', 'FACTORY_RESET', 'SYNC_TIME', 'CALIBRATE']) && (
          <Grid size={{ xs: 12, md: 6 }}>
            <Card variant="outlined">
              <CardHeader title="Device Lifecycle Commands" />
              <Divider />
              <CardContent>
                <Grid container spacing={2}>
                  {supportedKeys.has('RESTART') && (
                    <Grid size={{ xs: 6, sm: 3 }}>
                      <Button
                        variant="contained"
                        fullWidth
                        onClick={() => handleQuickCommand('RESTART')}
                        disabled={issueCommand.isPending}
                      >
                        Restart
                      </Button>
                    </Grid>
                  )}
                  {supportedKeys.has('FACTORY_RESET') && (
                    <Grid size={{ xs: 6, sm: 3 }}>
                      <Button
                        variant="contained"
                        color="error"
                        fullWidth
                        onClick={() => handleQuickCommand('FACTORY_RESET')}
                        disabled={issueCommand.isPending}
                      >
                        Factory Reset
                      </Button>
                    </Grid>
                  )}
                  {supportedKeys.has('SYNC_TIME') && (
                    <Grid size={{ xs: 6, sm: 3 }}>
                      <Button
                        variant="contained"
                        color="secondary"
                        fullWidth
                        onClick={() => handleQuickCommand('SYNC_TIME')}
                        disabled={issueCommand.isPending}
                      >
                        Sync Time
                      </Button>
                    </Grid>
                  )}
                  {supportedKeys.has('CALIBRATE') && (
                    <Grid size={{ xs: 6, sm: 3 }}>
                      <Button
                        variant="contained"
                        color="info"
                        fullWidth
                        onClick={() => handleQuickCommand('CALIBRATE')}
                        disabled={issueCommand.isPending}
                      >
                        Calibrate
                      </Button>
                    </Grid>
                  )}
                </Grid>
              </CardContent>
            </Card>
          </Grid>
        )}

        {/* Relay Controls (only when RELAY_SET is supported) */}
        {supportedKeys.has('RELAY_SET') && (
          <Grid size={{ xs: 12, md: 6 }}>
            <Card variant="outlined">
              <CardHeader title="Relay Controls" />
              <Divider />
              <CardContent>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
                  <Typography variant="body1" sx={{ fontWeight: 500 }}>
                    Relay 1
                  </Typography>
                  <FormControlLabel
                    control={
                      <Switch
                        checked={relayOn}
                        onChange={handleRelayChange}
                        disabled={issueCommand.isPending}
                      />
                    }
                    label={relayOn ? 'ON' : 'OFF'}
                  />
                </Box>
              </CardContent>
            </Card>
          </Grid>
        )}

        {/* Sampling Interval Control (only when SET_INTERVAL or SET_SAMPLING_INTERVAL supported) */}
        {hasAny(['SET_INTERVAL', 'SET_SAMPLING_INTERVAL']) && (
          <Grid size={{ xs: 12, md: 6 }}>
            <Card variant="outlined">
              <CardHeader title="Sampling Interval" />
              <Divider />
              <CardContent>
                <Box sx={{ display: 'flex', gap: 2 }}>
                  <TextField
                    label="Seconds"
                    type="number"
                    size="small"
                    value={interval}
                    onChange={(e) => setIntervalVal(e.target.value)}
                    disabled={issueCommand.isPending}
                  />
                  <Button
                    variant="outlined"
                    startIcon={<Timer size={16} />}
                    onClick={() =>
                      handleSendInterval(
                        supportedKeys.has('SET_SAMPLING_INTERVAL') ? 'SET_SAMPLING_INTERVAL' : 'SET_INTERVAL'
                      )
                    }
                    disabled={issueCommand.isPending}
                  >
                    Apply Interval
                  </Button>
                </Box>
              </CardContent>
            </Card>
          </Grid>
        )}

        {/* Firmware Metadata (from real device record) */}
        <Grid size={{ xs: 12, md: 6 }}>
          <Card variant="outlined">
            <CardHeader title="Firmware Metadata" />
            <Divider />
            <CardContent>
              <Box sx={{ display: 'flex', flexDirection: 'column' }}>
                <Typography variant="subtitle2" color="text.secondary">
                  Reported Version
                </Typography>
                <Typography variant="body1" sx={{ fontFamily: 'monospace' }}>
                  {device?.firmware_version || 'Not reported'}
                </Typography>
              </Box>
            </CardContent>
          </Card>
        </Grid>

        {/* Command Lifecycle History */}
        <Grid size={{ xs: 12 }}>
          <Card variant="outlined">
            <CardHeader
              title="Command Execution History"
              subheader="Lifecycle states: QUEUED → DELIVERED → ACKNOWLEDGED → COMPLETED (a queued command is not proof of device execution)"
            />
            <Divider />
            {isHistoryLoading ? (
              <Box sx={{ p: 3, display: 'flex', justifyContent: 'center' }}>
                <CircularProgress />
              </Box>
            ) : (
              <TableContainer>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Command</TableCell>
                      <TableCell>Status</TableCell>
                      <TableCell>Created At</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {commands?.map((cmd) => (
                      <TableRow key={cmd.id}>
                        <TableCell sx={{ fontFamily: 'monospace', fontWeight: 600 }}>
                          {cmd.command_type}
                        </TableCell>
                        <TableCell>
                          <CommandStatusChip status={cmd.status} />
                        </TableCell>
                        <TableCell>{dayjs(cmd.created_at).format('YYYY-MM-DD HH:mm:ss')}</TableCell>
                      </TableRow>
                    ))}
                    {(!commands || commands.length === 0) && (
                      <TableRow>
                        <TableCell colSpan={3} align="center">
                          No command history found.
                        </TableCell>
                      </TableRow>
                    )}
                  </TableBody>
                </Table>
              </TableContainer>
            )}
          </Card>
        </Grid>
      </Grid>
    </Box>
  );
};
