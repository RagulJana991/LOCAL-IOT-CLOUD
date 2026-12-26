import React, { useEffect, useState } from 'react';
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
  FormControl,
  FormControlLabel,
  Grid,
  InputLabel,
  MenuItem,
  Select,
  Switch,
  TextField,
  Typography,
} from '@mui/material';
import { CheckCircle2, AlertTriangle, XCircle, Save, ShieldCheck, Plus, Trash2, PlugZap } from 'lucide-react';
import {
  useDeviceCredentialsQuery,
  useDeviceProtocolConfigQuery,
  useDeviceProtocolRuntimeQuery,
  useProtocolAdaptersQuery,
  useUpsertDeviceProtocolConfigMutation,
  useValidateDeviceProtocolConfigMutation,
  useVerifyDeviceSouthboundMutation,
} from '../hooks/useDevices';
import { useSensorsQuery } from '../../sensors/hooks/useSensors';
import type {
  CommunicationMode,
  Device,
  ProtocolConfigProtocol,
} from '../types';

interface DeviceConnectivityTabProps {
  device: Device;
}

const PROTOCOL_OPTIONS: { value: ProtocolConfigProtocol; label: string }[] = [
  { value: 'MQTT', label: 'MQTT (Broker / PubSub)' },
  { value: 'HTTP', label: 'HTTP / HTTPS' },
  { value: 'COAP', label: 'CoAP (UDP)' },
  { value: 'WEBSOCKET', label: 'WebSocket' },
  { value: 'MODBUS_TCP', label: 'Modbus TCP' },
  { value: 'MODBUS_RTU', label: 'Modbus RTU (Serial RS485)' },
  { value: 'OPC_UA', label: 'OPC UA' },
  { value: 'SSH', label: 'SSH (Linux Management)' },
];

export const DeviceConnectivityTab: React.FC<DeviceConnectivityTabProps> = ({ device }) => {
  const { data: protoCfg, isLoading } = useDeviceProtocolConfigQuery(device.id);
  const { data: runtimeStatus } = useDeviceProtocolRuntimeQuery(device.id);
  const { data: adapters } = useProtocolAdaptersQuery();
  const { data: credentials } = useDeviceCredentialsQuery(device.id);
  const { data: sensorsData } = useSensorsQuery(device.id, 1, 100);
  const upsertMutation = useUpsertDeviceProtocolConfigMutation(device.id);
  const validateMutation = useValidateDeviceProtocolConfigMutation(device.id);
  const verifySouthboundMutation = useVerifyDeviceSouthboundMutation(device.id);

  const [protocol, setProtocol] = useState<ProtocolConfigProtocol>(
    (device.connectivity_protocol as ProtocolConfigProtocol) || 'MQTT'
  );
  const [communicationMode, setCommunicationMode] = useState<CommunicationMode>(
    device.communication_mode || 'PUSH'
  );
  const [credentialRef, setCredentialRef] = useState<string>('');
  const [cfg, setCfg] = useState<Record<string, any>>({});

  useEffect(() => {
    if (protoCfg) {
      setProtocol(protoCfg.protocol);
      setCommunicationMode(protoCfg.communication_mode);
      setCredentialRef(protoCfg.credential_ref || '');
      setCfg(protoCfg.config || {});
    }
  }, [protoCfg]);

  const activeAdapter = adapters?.find((a) => a.protocol === protocol) || protoCfg?.adapter_status;

  const setField = (key: string, value: any) => {
    setCfg((prev) => ({ ...prev, [key]: value }));
  };

  const handleProtocolChange = (nextProto: ProtocolConfigProtocol) => {
    setProtocol(nextProto);
    if (nextProto === 'MODBUS_TCP' || nextProto === 'MODBUS_RTU' || nextProto === 'OPC_UA') {
      setCommunicationMode('POLLING');
    } else if (nextProto === 'MQTT' || nextProto === 'COAP') {
      setCommunicationMode('PUSH');
    }

    if (nextProto === 'MQTT') {
      setCfg({
        broker_host: cfg.broker_host || 'localhost',
        broker_port: Number(cfg.broker_port) || 8883,
        use_tls: cfg.use_tls ?? true,
        client_id: cfg.client_id || device.id,
        username: cfg.username || device.id,
        telemetry_topic: cfg.telemetry_topic || `localiot/v1/devices/${device.id}/telemetry`,
        command_topic: cfg.command_topic || `localiot/v1/devices/${device.id}/commands/+`,
        qos: Number(cfg.qos ?? 1),
        keepalive_seconds: Number(cfg.keepalive_seconds ?? 60),
      });
    } else if (nextProto === 'HTTP') {
      setCfg({
        base_url: cfg.base_url || '',
        request_path: cfg.request_path || `/api/v1/devices/${device.id}/telemetry`,
        auth_method: 'api_key_header',
        use_tls: cfg.use_tls ?? true,
        verify_tls: cfg.verify_tls ?? true,
        reporting_interval_sec: Number(cfg.reporting_interval_sec ?? 10),
        timeout_sec: Number(cfg.timeout_sec ?? 10),
        retry_max_attempts: Number(cfg.retry_max_attempts ?? 3),
        heartbeat_interval_sec: Number(cfg.heartbeat_interval_sec ?? 30),
      });
    } else if (nextProto === 'COAP') {
      setCfg({
        host: cfg.host || device.ip_address || 'localhost',
        udp_port: Number(cfg.udp_port ?? 5683),
        resource_uri: cfg.resource_uri || '/telemetry',
        security_mode:
          cfg.security_mode && !['no_sec', 'dtls_cert'].includes(cfg.security_mode)
            ? cfg.security_mode
            : 'session_hmac',
        message_type: cfg.message_type || 'CON',
        session_bootstrap_path: cfg.session_bootstrap_path || `/api/v1/devices/${device.id}/coap-session`,
        ack_timeout_sec: Number(cfg.ack_timeout_sec ?? 2.0),
        max_retransmits: Number(cfg.max_retransmits ?? 4),
        reporting_interval_sec: Number(cfg.reporting_interval_sec ?? 10),
        heartbeat_interval_sec: Number(cfg.heartbeat_interval_sec ?? 30),
      });
    } else if (nextProto === 'WEBSOCKET') {
      setCfg({
        endpoint_url: cfg.endpoint_url || `wss://localhost/api/v1/telemetry/ws/devices/${device.id}`,
        direction: cfg.direction === 'bidirectional' ? 'bidirectional' : 'inbound',
        auth_method: cfg.auth_method === 'api_key_header' ? 'api_key_header' : 'ticket',
        reconnect_interval_sec: Number(cfg.reconnect_interval_sec ?? 5),
        verify_tls: cfg.verify_tls ?? true,
        heartbeat_interval_sec: Number(cfg.heartbeat_interval_sec ?? 30),
        ack_timeout_sec: Number(cfg.ack_timeout_sec ?? 5),
      });
    } else if (nextProto === 'MODBUS_TCP') {
      setCfg({
        host: cfg.host || device.ip_address || '150.50.170.1',
        port: Number(cfg.port ?? 502),
        unit_id: Number(cfg.unit_id ?? 1),
        function_code: Number(cfg.function_code ?? 3),
        register_map: cfg.register_map || [],
        polling_interval_sec: Number(cfg.polling_interval_sec ?? 5),
        timeout_ms: Number(cfg.timeout_ms ?? 2000),
        retries: Number(cfg.retries ?? 2),
        uplink_protocol: cfg.uplink_protocol || device.gateway_transport_protocol || 'MQTT',
      });
    } else if (nextProto === 'MODBUS_RTU') {
      setCfg({
        serial_port: cfg.serial_port || '/dev/ttyUSB0',
        baud_rate: Number(cfg.baud_rate ?? 9600),
        parity: cfg.parity || 'N',
        stop_bits: Number(cfg.stop_bits ?? 1),
        slave_id: Number(cfg.slave_id ?? 1),
        register_map: cfg.register_map || [],
        polling_interval_sec: Number(cfg.polling_interval_sec ?? 10),
      });
    } else if (nextProto === 'OPC_UA') {
      setCfg({
        endpoint_url: cfg.endpoint_url || 'opc.tcp://192.168.1.60:4840',
        security_policy: cfg.security_policy || 'None',
        security_mode: cfg.security_mode || 'None',
        auth_type: cfg.auth_type || 'anonymous',
        node_ids: cfg.node_ids || [],
        polling_interval_sec: Number(cfg.polling_interval_sec ?? 10),
      });
    } else if (nextProto === 'SSH') {
      setCfg({
        host: cfg.host || device.ip_address || '192.168.1.100',
        port: Number(cfg.port ?? 22),
        username: cfg.username || 'pi',
        auth_method: cfg.auth_method || 'key_ref',
        host_key_fingerprint: cfg.host_key_fingerprint || '',
      });
    }
  };

  const handleSave = () => {
    upsertMutation.mutate({
      protocol,
      communication_mode: communicationMode,
      credential_ref: credentialRef || null,
      config: cfg,
    });
  };

  if (isLoading) {
    return (
      <Box sx={{ p: 4, display: 'flex', justifyContent: 'center' }}>
        <CircularProgress />
      </Box>
    );
  }

  return (
    <Box sx={{ p: 2 }}>
      <Grid container spacing={3}>
        {/* Adapter Readiness Status Banner */}
        <Grid size={{ xs: 12 }}>
          {activeAdapter && (
            <Alert
              severity={
                activeAdapter.runtime_operational
                  ? 'success'
                  : activeAdapter.status === 'CONFIG_ONLY'
                    ? 'warning'
                    : 'error'
              }
              icon={
                activeAdapter.runtime_operational ? (
                  <CheckCircle2 size={18} />
                ) : activeAdapter.status === 'CONFIG_ONLY' ? (
                  <AlertTriangle size={18} />
                ) : (
                  <XCircle size={18} />
                )
              }
              action={
                <Chip
                  size="small"
                  label={activeAdapter.status}
                  color={
                    activeAdapter.runtime_operational
                      ? 'success'
                      : activeAdapter.status === 'CONFIG_ONLY'
                        ? 'warning'
                        : 'error'
                  }
                />
              }
            >
              <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>
                {activeAdapter.protocol} Adapter Readiness — {activeAdapter.runtime_operational ? 'Operational' : 'Not Operational'}
              </Typography>
              <Typography variant="body2">{activeAdapter.message}</Typography>
            </Alert>
          )}
        </Grid>

        {/* Live Runtime State & Delivery Metrics */}
        {runtimeStatus && (
          <Grid size={{ xs: 12 }}>
            <Card variant="outlined">
              <CardHeader
                title="Adapter Runtime & Delivery Metrics"
                subheader="Live server-side ingestion state, connection status, and edge-reported delivery stats"
                action={
                  <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
                    {runtimeStatus.northbound_state && (
                      <Chip
                        size="small"
                        variant="outlined"
                        label={`Northbound (${runtimeStatus.gateway_transport_protocol || 'Uplink'}): ${runtimeStatus.northbound_state}`}
                        color={runtimeStatus.northbound_state === 'ONLINE' ? 'success' : 'warning'}
                      />
                    )}
                    {runtimeStatus.southbound_state && (
                      <Chip
                        size="small"
                        variant="outlined"
                        label={`Southbound (${runtimeStatus.protocol}): ${runtimeStatus.southbound_state}`}
                        color={
                          runtimeStatus.southbound_state === 'ONLINE'
                            ? 'success'
                            : ['OFFLINE', 'ERROR', 'TIMEOUT'].includes(runtimeStatus.southbound_state)
                              ? 'error'
                              : 'warning'
                        }
                      />
                    )}
                    <Chip
                      size="small"
                      label={`Overall: ${runtimeStatus.connection_state}`}
                      color={
                        runtimeStatus.connection_state === 'ONLINE'
                          ? 'success'
                          : runtimeStatus.connection_state === 'AWAITING_HEARTBEAT'
                            ? 'info'
                            : ['AUTH_FAILED', 'NOT_SUPPORTED', 'SOUTHBOUND_OFFLINE', 'GATEWAY_OFFLINE'].includes(
                                  runtimeStatus.connection_state
                                )
                              ? 'error'
                              : 'warning'
                      }
                    />
                  </Box>
                }
              />
              <Divider />
              <CardContent>
                <Grid container spacing={2}>
                  <Grid size={{ xs: 6, sm: 3, md: 2 }}>
                    <Typography variant="caption" color="text.secondary">
                      Messages Received
                    </Typography>
                    <Typography variant="h6" sx={{ fontWeight: 700 }}>
                      {runtimeStatus.message_count}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6, sm: 3, md: 2 }}>
                    <Typography variant="caption" color="text.secondary">
                      Retransmissions / Dedup
                    </Typography>
                    <Typography variant="h6" sx={{ fontWeight: 700 }}>
                      {runtimeStatus.edge_retransmissions ?? runtimeStatus.duplicate_count}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6, sm: 3, md: 2 }}>
                    <Typography variant="caption" color="text.secondary">
                      Ingestion Errors
                    </Typography>
                    <Typography
                      variant="h6"
                      sx={{ fontWeight: 700 }}
                      color={runtimeStatus.error_count > 0 ? 'error.main' : 'text.primary'}
                    >
                      {runtimeStatus.error_count}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6, sm: 3, md: 2 }}>
                    <Typography variant="caption" color="text.secondary">
                      Offline Queue Depth
                    </Typography>
                    <Typography variant="h6" sx={{ fontWeight: 700 }}>
                      {runtimeStatus.offline_queue_depth ?? '—'}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6, sm: 3, md: 2 }}>
                    <Typography variant="caption" color="text.secondary">
                      Southbound Reads (OK / Fail)
                    </Typography>
                    <Typography variant="h6" sx={{ fontWeight: 700 }}>
                      {runtimeStatus.southbound_details?.successful_reads ?? 0} /{' '}
                      {runtimeStatus.southbound_details?.failed_reads ?? 0}
                    </Typography>
                  </Grid>
                  <Grid size={{ xs: 6, sm: 3, md: 2 }}>
                    <Typography variant="caption" color="text.secondary">
                      {protocol === 'WEBSOCKET' ? 'Active WS Sessions' : 'Last Protocol'}
                    </Typography>
                    <Typography variant="h6" sx={{ fontWeight: 700 }}>
                      {protocol === 'WEBSOCKET'
                        ? runtimeStatus.active_ws_sessions
                        : runtimeStatus.last_protocol || runtimeStatus.protocol}
                    </Typography>
                  </Grid>
                  {runtimeStatus.southbound_details?.last_error && (
                    <Grid size={{ xs: 12 }}>
                      <Alert severity="error">
                        Southbound Error ({runtimeStatus.protocol}): {runtimeStatus.southbound_details.last_error}
                      </Alert>
                    </Grid>
                  )}
                  {runtimeStatus.last_error && (
                    <Grid size={{ xs: 12 }}>
                      <Alert severity="warning">
                        Last Error ({runtimeStatus.last_error_protocol || runtimeStatus.protocol}): {runtimeStatus.last_error}
                      </Alert>
                    </Grid>
                  )}
                </Grid>
              </CardContent>
            </Card>
          </Grid>
        )}

        {/* Core Connectivity Settings */}
        <Grid size={{ xs: 12, md: 8 }}>
          <Card variant="outlined">
            <CardHeader
              title="Protocol Configuration"
              subheader="Typed, validated protocol parameters stored separately from device identity. Plaintext secrets are never stored here."
            />
            <Divider />
            <CardContent>
              <Grid container spacing={2}>
                <Grid size={{ xs: 12, sm: 4 }}>
                  <FormControl fullWidth size="small">
                    <InputLabel>Protocol</InputLabel>
                    <Select
                      label="Protocol"
                      value={protocol}
                      onChange={(e) => handleProtocolChange(e.target.value as ProtocolConfigProtocol)}
                    >
                      {PROTOCOL_OPTIONS.map((opt) => (
                        <MenuItem key={opt.value} value={opt.value}>
                          {opt.label}
                        </MenuItem>
                      ))}
                    </Select>
                  </FormControl>
                </Grid>

                <Grid size={{ xs: 12, sm: 4 }}>
                  <FormControl fullWidth size="small">
                    <InputLabel>Communication Mode</InputLabel>
                    <Select
                      label="Communication Mode"
                      value={communicationMode}
                      onChange={(e) => setCommunicationMode(e.target.value as CommunicationMode)}
                    >
                      <MenuItem value="PUSH">PUSH (Device publishes)</MenuItem>
                      <MenuItem value="POLLING">POLLING (Server/Gateway polls)</MenuItem>
                    </Select>
                  </FormControl>
                </Grid>

                <Grid size={{ xs: 12, sm: 4 }}>
                  <TextField
                    fullWidth
                    size="small"
                    label="Credential Reference (key_id / alias)"
                    value={credentialRef}
                    onChange={(e) => setCredentialRef(e.target.value)}
                    placeholder="e.g. HP74lGPyzYdvgXOw"
                  />
                </Grid>

                {/* Protocol-specific fields */}
                {protocol === 'MQTT' && (
                  <>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Broker Host"
                        value={cfg.broker_host || ''}
                        onChange={(e) => setField('broker_host', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Broker Port"
                        value={cfg.broker_port ?? 8883}
                        onChange={(e) => setField('broker_port', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <FormControlLabel
                        control={
                          <Switch
                            checked={Boolean(cfg.use_tls ?? true)}
                            onChange={(e) => setField('use_tls', e.target.checked)}
                          />
                        }
                        label="Use TLS"
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Client ID"
                        value={cfg.client_id || ''}
                        onChange={(e) => setField('client_id', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Username"
                        value={cfg.username || ''}
                        onChange={(e) => setField('username', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 8 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Telemetry Topic"
                        value={cfg.telemetry_topic || ''}
                        onChange={(e) => setField('telemetry_topic', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <FormControl fullWidth size="small">
                        <InputLabel>QoS</InputLabel>
                        <Select
                          label="QoS"
                          value={cfg.qos ?? 1}
                          onChange={(e) => setField('qos', Number(e.target.value))}
                        >
                          <MenuItem value={0}>0 (At most once)</MenuItem>
                          <MenuItem value={1}>1 (At least once)</MenuItem>
                          <MenuItem value={2}>2 (Exactly once)</MenuItem>
                        </Select>
                      </FormControl>
                    </Grid>
                    <Grid size={{ xs: 12 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Command Subscribe Topic"
                        value={cfg.command_topic || ''}
                        onChange={(e) => setField('command_topic', e.target.value)}
                      />
                    </Grid>
                  </>
                )}

                {protocol === 'HTTP' && (
                  <>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Base URL (optional for push-to-cloud)"
                        value={cfg.base_url || ''}
                        onChange={(e) => setField('base_url', e.target.value)}
                        placeholder="https://150.50.170.2"
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Request Path"
                        value={cfg.request_path || `/api/v1/devices/${device.id}/telemetry`}
                        onChange={(e) => setField('request_path', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <FormControl fullWidth size="small">
                        <InputLabel>Auth Method</InputLabel>
                        <Select
                          label="Auth Method"
                          value={cfg.auth_method || 'api_key_header'}
                          onChange={(e) => setField('auth_method', e.target.value)}
                        >
                          <MenuItem value="api_key_header">X-Device-Key Header</MenuItem>
                          <MenuItem value="bearer_ref" disabled>
                            Bearer Token Ref (Not Supported)
                          </MenuItem>
                          <MenuItem value="basic_ref" disabled>
                            Basic Auth Ref (Not Supported)
                          </MenuItem>
                          <MenuItem value="mtls" disabled>
                            mTLS (Not Supported)
                          </MenuItem>
                          <MenuItem value="none" disabled>
                            None (Disabled)
                          </MenuItem>
                        </Select>
                      </FormControl>
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Reporting Interval (s)"
                        value={cfg.reporting_interval_sec ?? 10}
                        onChange={(e) => setField('reporting_interval_sec', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="HTTP Timeout (s)"
                        value={cfg.timeout_sec ?? 10}
                        onChange={(e) => setField('timeout_sec', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Max Retries"
                        value={cfg.retry_max_attempts ?? 3}
                        onChange={(e) => setField('retry_max_attempts', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Heartbeat Interval (s)"
                        value={cfg.heartbeat_interval_sec ?? 30}
                        onChange={(e) => setField('heartbeat_interval_sec', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 2 }}>
                      <FormControlLabel
                        control={
                          <Switch
                            checked={Boolean(cfg.use_tls ?? true)}
                            onChange={(e) => setField('use_tls', e.target.checked)}
                          />
                        }
                        label="Use TLS"
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 2 }}>
                      <FormControlLabel
                        control={
                          <Switch
                            checked={Boolean(cfg.verify_tls ?? true)}
                            onChange={(e) => setField('verify_tls', e.target.checked)}
                          />
                        }
                        label="Verify CA"
                      />
                    </Grid>
                  </>
                )}

                {protocol === 'COAP' && (
                  <>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Host"
                        value={cfg.host || ''}
                        onChange={(e) => setField('host', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="UDP Port"
                        value={cfg.udp_port ?? 5683}
                        onChange={(e) => setField('udp_port', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <FormControl fullWidth size="small">
                        <InputLabel>Message Type</InputLabel>
                        <Select
                          label="Message Type"
                          value={cfg.message_type || 'CON'}
                          onChange={(e) => setField('message_type', e.target.value)}
                        >
                          <MenuItem value="CON">CON (Confirmable)</MenuItem>
                          <MenuItem value="NON">NON (Non-confirmable)</MenuItem>
                        </Select>
                      </FormControl>
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Resource URI"
                        value={cfg.resource_uri || '/telemetry'}
                        onChange={(e) => setField('resource_uri', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <FormControl fullWidth size="small">
                        <InputLabel>Security Mode</InputLabel>
                        <Select
                          label="Security Mode"
                          value={cfg.security_mode || 'session_hmac'}
                          onChange={(e) => setField('security_mode', e.target.value)}
                        >
                          <MenuItem value="session_hmac">HTTPS Session + HMAC-SHA256</MenuItem>
                          <MenuItem value="session_aead">HTTPS Session + AES-256-GCM</MenuItem>
                          <MenuItem value="psk_ref">PSK Ref (Session Key)</MenuItem>
                          <MenuItem
                            value="dtls_cert"
                            disabled={!activeAdapter?.dependencies_present?.dtls}
                          >
                            DTLS Certificate {activeAdapter?.dependencies_present?.dtls ? '' : '(Unavailable)'}
                          </MenuItem>
                          <MenuItem value="no_sec" disabled>
                            NoSec (Disabled for Auth)
                          </MenuItem>
                        </Select>
                      </FormControl>
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Session Bootstrap Path (HTTPS)"
                        value={cfg.session_bootstrap_path || `/api/v1/devices/${device.id}/coap-session`}
                        onChange={(e) => setField('session_bootstrap_path', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="ACK Timeout (s)"
                        value={cfg.ack_timeout_sec ?? 2.0}
                        onChange={(e) => setField('ack_timeout_sec', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Max Retransmits"
                        value={cfg.max_retransmits ?? 4}
                        onChange={(e) => setField('max_retransmits', Number(e.target.value))}
                      />
                    </Grid>
                  </>
                )}

                {protocol === 'WEBSOCKET' && (
                  <>
                    <Grid size={{ xs: 12, sm: 8 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Endpoint URL (ws:// or wss://)"
                        value={cfg.endpoint_url || ''}
                        onChange={(e) => setField('endpoint_url', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <FormControl fullWidth size="small">
                        <InputLabel>Auth Method</InputLabel>
                        <Select
                          label="Auth Method"
                          value={cfg.auth_method || 'ticket'}
                          onChange={(e) => setField('auth_method', e.target.value)}
                        >
                          <MenuItem value="ticket">One-Time Device WS Ticket</MenuItem>
                          <MenuItem value="api_key_header">X-Device-Key Header</MenuItem>
                          <MenuItem value="bearer_ref" disabled>
                            Bearer Token Ref (Not Supported)
                          </MenuItem>
                          <MenuItem value="none" disabled>
                            None (Disabled)
                          </MenuItem>
                        </Select>
                      </FormControl>
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <FormControl fullWidth size="small">
                        <InputLabel>Direction</InputLabel>
                        <Select
                          label="Direction"
                          value={cfg.direction || 'inbound'}
                          onChange={(e) => setField('direction', e.target.value)}
                        >
                          <MenuItem value="inbound">Inbound (Device pushes to PC1)</MenuItem>
                          <MenuItem value="bidirectional">Bidirectional</MenuItem>
                          <MenuItem value="outbound" disabled>
                            Outbound (Not Supported)
                          </MenuItem>
                        </Select>
                      </FormControl>
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Reconnect Interval (s)"
                        value={cfg.reconnect_interval_sec ?? 5}
                        onChange={(e) => setField('reconnect_interval_sec', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Heartbeat Interval (s)"
                        value={cfg.heartbeat_interval_sec ?? 30}
                        onChange={(e) => setField('heartbeat_interval_sec', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 2 }}>
                      <FormControlLabel
                        control={
                          <Switch
                            checked={Boolean(cfg.verify_tls ?? true)}
                            onChange={(e) => setField('verify_tls', e.target.checked)}
                          />
                        }
                        label="Verify CA"
                      />
                    </Grid>
                  </>
                )}

                {protocol === 'MODBUS_TCP' && (
                  <>
                    <Grid size={{ xs: 12, sm: 5 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Modbus TCP Host / IP (Southbound)"
                        value={cfg.host || ''}
                        onChange={(e) => setField('host', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 2 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Port"
                        value={cfg.port ?? 502}
                        onChange={(e) => setField('port', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 2 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Default Unit ID"
                        value={cfg.unit_id ?? 1}
                        onChange={(e) => setField('unit_id', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <FormControl fullWidth size="small">
                        <InputLabel>Default Func Code</InputLabel>
                        <Select
                          label="Default Func Code"
                          value={cfg.function_code ?? 3}
                          onChange={(e) => setField('function_code', Number(e.target.value))}
                        >
                          <MenuItem value={3}>FC 3 (Holding)</MenuItem>
                          <MenuItem value={4}>FC 4 (Input)</MenuItem>
                          <MenuItem value={1}>FC 1 (Coil)</MenuItem>
                          <MenuItem value={2}>FC 2 (Discrete)</MenuItem>
                        </Select>
                      </FormControl>
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <FormControl fullWidth size="small">
                        <InputLabel>Gateway Uplink (Northbound)</InputLabel>
                        <Select
                          label="Gateway Uplink (Northbound)"
                          value={cfg.uplink_protocol || device.gateway_transport_protocol || 'MQTT'}
                          onChange={(e) => setField('uplink_protocol', e.target.value)}
                        >
                          <MenuItem value="MQTT">MQTT (MQTTS 8883)</MenuItem>
                          <MenuItem value="HTTP">HTTP (HTTPS 443)</MenuItem>
                          <MenuItem value="COAP">CoAP (UDP 5683)</MenuItem>
                          <MenuItem value="WEBSOCKET">WebSocket (WSS 443)</MenuItem>
                        </Select>
                      </FormControl>
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Polling Interval (s)"
                        value={cfg.polling_interval_sec ?? 5}
                        onChange={(e) => setField('polling_interval_sec', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Timeout (ms)"
                        value={cfg.timeout_ms ?? 2000}
                        onChange={(e) => setField('timeout_ms', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Read Retries"
                        value={cfg.retries ?? 2}
                        onChange={(e) => setField('retries', Number(e.target.value))}
                      />
                    </Grid>

                    {/* Per-Sensor Register Mappings */}
                    <Grid size={{ xs: 12 }}>
                      <Divider sx={{ my: 1 }} />
                      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1.5 }}>
                        <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>
                          Per-Sensor Modbus Register Mappings
                        </Typography>
                        <Button
                          size="small"
                          variant="outlined"
                          startIcon={<Plus size={14} />}
                          onClick={() => {
                            const existing = Array.isArray(cfg.register_map) ? cfg.register_map : [];
                            const firstUnusedSensor = sensorsData?.items?.find(
                              (s) => !existing.some((r: any) => (r.sensor_code || r.name) === s.code)
                            );
                            const nextItem = {
                              name: firstUnusedSensor?.code || `REG_${existing.length + 1}`,
                              sensor_code: firstUnusedSensor?.code || `REG_${existing.length + 1}`,
                              unit_id: cfg.unit_id ?? 1,
                              function_code: cfg.function_code ?? 3,
                              address: existing.length,
                              register_offset: 0,
                              count: 1,
                              data_type: 'uint16',
                              word_order: 'big',
                              byte_order: 'big',
                              scale: 1.0,
                              offset: 0.0,
                              polling_interval_sec: cfg.polling_interval_sec ?? 5,
                              unit: firstUnusedSensor?.unit || '',
                            };
                            setField('register_map', [...existing, nextItem]);
                          }}
                        >
                          Add Register Mapping
                        </Button>
                      </Box>

                      {(Array.isArray(cfg.register_map) ? cfg.register_map : []).map((row: any, idx: number) => {
                        const updateRow = (patch: Record<string, any>) => {
                          const next = [...(cfg.register_map || [])];
                          next[idx] = { ...next[idx], ...patch };
                          setField('register_map', next);
                        };
                        const removeRow = () => {
                          const next = [...(cfg.register_map || [])];
                          next.splice(idx, 1);
                          setField('register_map', next);
                        };
                        return (
                          <Box
                            key={idx}
                            sx={{
                              p: 1.5,
                              mb: 1,
                              border: '1px solid',
                              borderColor: 'divider',
                              borderRadius: 1,
                              bgcolor: 'background.default',
                            }}
                          >
                            <Grid container spacing={1.25} sx={{ alignItems: 'center' }}>
                              <Grid size={{ xs: 12, sm: 3 }}>
                                <TextField
                                  fullWidth
                                  size="small"
                                  label="Sensor Code"
                                  value={row.sensor_code || row.name || ''}
                                  onChange={(e) => updateRow({ sensor_code: e.target.value, name: e.target.value })}
                                />
                              </Grid>
                              <Grid size={{ xs: 6, sm: 1.5 }}>
                                <TextField
                                  fullWidth
                                  size="small"
                                  type="number"
                                  label="Unit"
                                  value={row.unit_id ?? cfg.unit_id ?? 1}
                                  onChange={(e) => updateRow({ unit_id: Number(e.target.value) })}
                                />
                              </Grid>
                              <Grid size={{ xs: 6, sm: 1.5 }}>
                                <TextField
                                  fullWidth
                                  size="small"
                                  type="number"
                                  label="FC"
                                  value={row.function_code ?? cfg.function_code ?? 3}
                                  onChange={(e) => updateRow({ function_code: Number(e.target.value) })}
                                />
                              </Grid>
                              <Grid size={{ xs: 6, sm: 1.5 }}>
                                <TextField
                                  fullWidth
                                  size="small"
                                  type="number"
                                  label="Addr"
                                  value={row.address ?? 0}
                                  onChange={(e) => updateRow({ address: Number(e.target.value) })}
                                />
                              </Grid>
                              <Grid size={{ xs: 6, sm: 1.5 }}>
                                <TextField
                                  fullWidth
                                  size="small"
                                  type="number"
                                  label="Offset"
                                  value={row.register_offset ?? 0}
                                  onChange={(e) => updateRow({ register_offset: Number(e.target.value) })}
                                />
                              </Grid>
                              <Grid size={{ xs: 6, sm: 3 }}>
                                <FormControl fullWidth size="small">
                                  <InputLabel>Data Type</InputLabel>
                                  <Select
                                    label="Data Type"
                                    value={row.data_type || 'uint16'}
                                    onChange={(e) => {
                                      const dt = e.target.value;
                                      const minCount = ['float32', 'uint32', 'int32'].includes(dt) ? 2 : 1;
                                      updateRow({ data_type: dt, count: minCount });
                                    }}
                                  >
                                    <MenuItem value="uint16">uint16 (1)</MenuItem>
                                    <MenuItem value="int16">int16 (1)</MenuItem>
                                    <MenuItem value="uint32">uint32 (2)</MenuItem>
                                    <MenuItem value="int32">int32 (2)</MenuItem>
                                    <MenuItem value="float32">float32 (2)</MenuItem>
                                    <MenuItem value="bool">bool (1)</MenuItem>
                                  </Select>
                                </FormControl>
                              </Grid>
                              <Grid size={{ xs: 4, sm: 2 }}>
                                <TextField
                                  fullWidth
                                  size="small"
                                  type="number"
                                  label="Count"
                                  value={row.count ?? 1}
                                  onChange={(e) => updateRow({ count: Number(e.target.value) })}
                                />
                              </Grid>
                              <Grid size={{ xs: 4, sm: 2 }}>
                                <TextField
                                  fullWidth
                                  size="small"
                                  type="number"
                                  slotProps={{ htmlInput: { step: '0.001' } }}
                                  label="Scale"
                                  value={row.scale ?? 1.0}
                                  onChange={(e) => updateRow({ scale: Number(e.target.value) })}
                                />
                              </Grid>
                              <Grid size={{ xs: 4, sm: 2 }}>
                                <TextField
                                  fullWidth
                                  size="small"
                                  type="number"
                                  slotProps={{ htmlInput: { step: '0.01' } }}
                                  label="Val Offset"
                                  value={row.offset ?? 0.0}
                                  onChange={(e) => updateRow({ offset: Number(e.target.value) })}
                                />
                              </Grid>
                              <Grid size={{ xs: 5, sm: 2 }}>
                                <TextField
                                  fullWidth
                                  size="small"
                                  type="number"
                                  label="Poll (s)"
                                  value={row.polling_interval_sec ?? cfg.polling_interval_sec ?? 5}
                                  onChange={(e) => updateRow({ polling_interval_sec: Number(e.target.value) })}
                                />
                              </Grid>
                              <Grid size={{ xs: 5, sm: 3 }}>
                                <FormControl fullWidth size="small">
                                  <InputLabel>Word Order</InputLabel>
                                  <Select
                                    label="Word Order"
                                    value={row.word_order || 'big'}
                                    onChange={(e) => updateRow({ word_order: e.target.value })}
                                  >
                                    <MenuItem value="big">Big (AB CD)</MenuItem>
                                    <MenuItem value="little">Little (CD AB)</MenuItem>
                                  </Select>
                                </FormControl>
                              </Grid>
                              <Grid size={{ xs: 2, sm: 1 }}>
                                <Button color="error" size="small" onClick={removeRow} title="Remove mapping">
                                  <Trash2 size={16} />
                                </Button>
                              </Grid>
                            </Grid>
                          </Box>
                        );
                      })}
                    </Grid>
                  </>
                )}

                {protocol === 'MODBUS_RTU' && (
                  <>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Serial Port"
                        value={cfg.serial_port || '/dev/ttyUSB0'}
                        onChange={(e) => setField('serial_port', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 2 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Baud Rate"
                        value={cfg.baud_rate ?? 9600}
                        onChange={(e) => setField('baud_rate', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 2 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Parity (N/E/O)"
                        value={cfg.parity || 'N'}
                        onChange={(e) => setField('parity', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 2 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Stop Bits"
                        value={cfg.stop_bits ?? 1}
                        onChange={(e) => setField('stop_bits', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 2 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Slave ID"
                        value={cfg.slave_id ?? 1}
                        onChange={(e) => setField('slave_id', Number(e.target.value))}
                      />
                    </Grid>
                  </>
                )}

                {protocol === 'OPC_UA' && (
                  <>
                    <Grid size={{ xs: 12, sm: 8 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="OPC UA Endpoint URL (opc.tcp://...)"
                        value={cfg.endpoint_url || ''}
                        onChange={(e) => setField('endpoint_url', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="Polling Interval (s)"
                        value={cfg.polling_interval_sec ?? 10}
                        onChange={(e) => setField('polling_interval_sec', Number(e.target.value))}
                      />
                    </Grid>
                  </>
                )}

                {protocol === 'SSH' && (
                  <>
                    <Grid size={{ xs: 12, sm: 5 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="SSH Host"
                        value={cfg.host || ''}
                        onChange={(e) => setField('host', e.target.value)}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 3 }}>
                      <TextField
                        fullWidth
                        size="small"
                        type="number"
                        label="SSH Port"
                        value={cfg.port ?? 22}
                        onChange={(e) => setField('port', Number(e.target.value))}
                      />
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      <TextField
                        fullWidth
                        size="small"
                        label="Username"
                        value={cfg.username || ''}
                        onChange={(e) => setField('username', e.target.value)}
                      />
                    </Grid>
                  </>
                )}

                <Grid size={{ xs: 12 }} sx={{ display: 'flex', gap: 1.5, pt: 1, flexWrap: 'wrap' }}>
                  <Button
                    variant="contained"
                    startIcon={<Save size={16} />}
                    onClick={handleSave}
                    disabled={upsertMutation.isPending}
                  >
                    {upsertMutation.isPending ? 'Saving...' : 'Save Protocol Config'}
                  </Button>
                  <Button
                    variant="outlined"
                    startIcon={<ShieldCheck size={16} />}
                    onClick={() => validateMutation.mutate()}
                    disabled={validateMutation.isPending}
                  >
                    Validate Schema &amp; Adapter
                  </Button>
                  {protocol === 'MODBUS_TCP' && (
                    <Button
                      variant="outlined"
                      color="secondary"
                      startIcon={<PlugZap size={16} />}
                      onClick={() => verifySouthboundMutation.mutate()}
                      disabled={verifySouthboundMutation.isPending}
                    >
                      {verifySouthboundMutation.isPending ? 'Probing Modbus...' : 'Verify Southbound Read'}
                    </Button>
                  )}
                </Grid>
              </Grid>
            </CardContent>
          </Card>
        </Grid>

        {/* Credential References & Validation Summary */}
        <Grid size={{ xs: 12, md: 4 }}>
          <Card variant="outlined">
            <CardHeader title="Credential References" subheader="Select an active key_id reference" />
            <Divider />
            <CardContent>
              {credentials && credentials.length > 0 ? (
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                  {credentials.map((cred: any) => (
                    <Box
                      key={cred.id}
                      sx={{
                        p: 1.25,
                        border: '1px solid',
                        borderColor: credentialRef === cred.key_id ? 'primary.main' : 'divider',
                        borderRadius: 1,
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                      }}
                    >
                      <Box>
                        <Typography variant="body2" sx={{ fontWeight: 600 }}>
                          {cred.name}
                        </Typography>
                        <Typography variant="caption" color="text.secondary" sx={{ fontFamily: 'monospace' }}>
                          {cred.key_id}
                        </Typography>
                      </Box>
                      <Button
                        size="small"
                        variant={credentialRef === cred.key_id ? 'contained' : 'outlined'}
                        onClick={() => setCredentialRef(cred.key_id)}
                      >
                        {credentialRef === cred.key_id ? 'Selected' : 'Use'}
                      </Button>
                    </Box>
                  ))}
                </Box>
              ) : (
                <Typography variant="body2" color="text.secondary">
                  No active device credentials found.
                </Typography>
              )}

              <Divider sx={{ my: 2 }} />
              <Typography variant="subtitle2" gutterBottom>
                Last Validation
              </Typography>
              <Chip
                size="small"
                label={protoCfg?.last_validation_status || 'UNCONFIGURED'}
                color={protoCfg?.last_validation_status === 'VALIDATED' || protoCfg?.last_validation_status === 'OPERATIONAL' ? 'success' : 'default'}
                sx={{ mb: 1 }}
              />
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                {protoCfg?.last_validation_message || 'Save configuration to record validation status.'}
              </Typography>
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Box>
  );
};
