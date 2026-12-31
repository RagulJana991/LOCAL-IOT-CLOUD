import type { FC } from 'react';
import {
  Alert,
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
import type { ConnectivityProtocol, GatewayTransportProtocol } from '../types';
import { GATEWAY_TRANSPORT_OPTIONS } from '../utils/templateFormatting';

interface ProtocolConfigurationEditorProps {
  protocol: ConnectivityProtocol;
  gatewayTransportProtocol?: GatewayTransportProtocol | null;
  value: Record<string, unknown>;
  onChange: (next: Record<string, unknown>) => void;
  readOnly?: boolean;
}

export const ProtocolConfigurationEditor: FC<ProtocolConfigurationEditorProps> = ({
  protocol,
  gatewayTransportProtocol,
  value,
  onChange,
  readOnly = false,
}) => {
  const setField = (key: string, fieldVal: unknown) => {
    const next = { ...value };
    if (fieldVal === '' || fieldVal === undefined || fieldVal === null) {
      delete next[key];
    } else {
      next[key] = fieldVal;
    }
    onChange(next);
  };

  const numVal = (key: string, fallback: number): number | '' => {
    const v = value[key];
    return typeof v === 'number' ? v : fallback;
  };

  const strVal = (key: string, fallback = ''): string => {
    const v = value[key];
    return typeof v === 'string' ? v : fallback;
  };

  const boolVal = (key: string, fallback: boolean): boolean => {
    const v = value[key];
    return typeof v === 'boolean' ? v : fallback;
  };

  const showUplinkSelector = (
    <Grid size={{ xs: 12, sm: 6, md: 4 }}>
      <FormControl fullWidth size="small" disabled={readOnly}>
        <InputLabel>Uplink Protocol</InputLabel>
        <Select
          label="Uplink Protocol"
          value={strVal('uplink_protocol', gatewayTransportProtocol ?? '')}
          onChange={(e) => setField('uplink_protocol', e.target.value || undefined)}
        >
          <MenuItem value="">Inherit from classification</MenuItem>
          {GATEWAY_TRANSPORT_OPTIONS.map((g) => (
            <MenuItem key={g.value} value={g.value}>
              {g.label}
            </MenuItem>
          ))}
        </Select>
      </FormControl>
    </Grid>
  );

  return (
    <Grid container spacing={2.5}>
      <Grid size={{ xs: 12 }}>
        <Typography variant="h6" sx={{ fontWeight: 700, mb: 0.5 }}>
          Protocol Configuration — {protocol.replace(/_/g, ' ')}
        </Typography>
        <Typography variant="body2" color="text.secondary">
          Reusable protocol defaults validated against the Phase 5A.3.2-C backend schema.
        </Typography>
      </Grid>

      <Grid size={{ xs: 12 }}>
        <Alert severity="info">
          <strong>Reusable defaults only:</strong> Authentication credentials, passwords, enrollment
          tokens, private keys, concrete equipment IP addresses, hostnames, and actual Modbus slave
          unit IDs are intentionally excluded from templates and configured per deployed device.
        </Alert>
      </Grid>

      {protocol === 'MODBUS_TCP' && (
        <>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField
              fullWidth size="small" type="number" disabled={readOnly}
              label="Default TCP Port"
              value={numVal('port', 502)}
              onChange={(e) => setField('port', e.target.value === '' ? undefined : Number(e.target.value))}
              slotProps={{ htmlInput: { min: 1, max: 65535 } }}
            />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Default Function Code</InputLabel>
              <Select
                label="Default Function Code"
                value={numVal('function_code', 3)}
                onChange={(e) => setField('function_code', Number(e.target.value))}
              >
                <MenuItem value={1}>FC 1 — Read Coils</MenuItem>
                <MenuItem value={2}>FC 2 — Read Discrete Inputs</MenuItem>
                <MenuItem value={3}>FC 3 — Read Holding Registers</MenuItem>
                <MenuItem value={4}>FC 4 — Read Input Registers</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField
              fullWidth size="small" type="number" disabled={readOnly}
              label="Polling Interval (sec)"
              value={numVal('polling_interval_sec', 5)}
              onChange={(e) => setField('polling_interval_sec', e.target.value === '' ? undefined : Number(e.target.value))}
              slotProps={{ htmlInput: { min: 1, max: 86400 } }}
            />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField
              fullWidth size="small" type="number" disabled={readOnly}
              label="Timeout (ms)"
              value={numVal('timeout_ms', 2000)}
              onChange={(e) => setField('timeout_ms', e.target.value === '' ? undefined : Number(e.target.value))}
              slotProps={{ htmlInput: { min: 200, max: 30000 } }}
            />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField
              fullWidth size="small" type="number" disabled={readOnly}
              label="Retries"
              value={numVal('retries', 2)}
              onChange={(e) => setField('retries', e.target.value === '' ? undefined : Number(e.target.value))}
              slotProps={{ htmlInput: { min: 0, max: 10 } }}
            />
          </Grid>
          {showUplinkSelector}
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Word Order</InputLabel>
              <Select
                label="Word Order"
                value={strVal('word_order', 'big')}
                onChange={(e) => setField('word_order', e.target.value)}
              >
                <MenuItem value="big">Big Endian</MenuItem>
                <MenuItem value="little">Little Endian</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Byte Order</InputLabel>
              <Select
                label="Byte Order"
                value={strVal('byte_order', 'big')}
                onChange={(e) => setField('byte_order', e.target.value)}
              >
                <MenuItem value="big">Big Endian</MenuItem>
                <MenuItem value="little">Little Endian</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Register Base</InputLabel>
              <Select
                label="Register Base"
                value={numVal('register_base', 0)}
                onChange={(e) => setField('register_base', Number(e.target.value))}
              >
                <MenuItem value={0}>0-based addressing</MenuItem>
                <MenuItem value={1}>1-based addressing</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12 }}>
            <FormControlLabel
              control={
                <Switch
                  disabled={readOnly}
                  checked={boolVal('zero_based_addressing', true)}
                  onChange={(e) => setField('zero_based_addressing', e.target.checked)}
                />
              }
              label="Zero-based register addressing"
            />
          </Grid>
        </>
      )}

      {protocol === 'MODBUS_RTU' && (
        <>
          <Grid size={{ xs: 12 }}>
            <Alert severity="warning">
              Configuration schema supported only — live MODBUS RTU runtime polling is not enabled
              on the backend yet.
            </Alert>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Baud Rate</InputLabel>
              <Select
                label="Baud Rate"
                value={numVal('baud_rate', 9600)}
                onChange={(e) => setField('baud_rate', Number(e.target.value))}
              >
                {[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200].map((b) => (
                  <MenuItem key={b} value={b}>{b}</MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Parity</InputLabel>
              <Select label="Parity" value={strVal('parity', 'N')} onChange={(e) => setField('parity', e.target.value)}>
                <MenuItem value="N">None (N)</MenuItem>
                <MenuItem value="E">Even (E)</MenuItem>
                <MenuItem value="O">Odd (O)</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Stop Bits</InputLabel>
              <Select label="Stop Bits" value={numVal('stop_bits', 1)} onChange={(e) => setField('stop_bits', Number(e.target.value))}>
                <MenuItem value={1}>1</MenuItem>
                <MenuItem value={2}>2</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Data Bits</InputLabel>
              <Select label="Data Bits" value={numVal('data_bits', 8)} onChange={(e) => setField('data_bits', Number(e.target.value))}>
                <MenuItem value={7}>7</MenuItem>
                <MenuItem value={8}>8</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Default Function Code</InputLabel>
              <Select label="Default Function Code" value={numVal('function_code', 3)} onChange={(e) => setField('function_code', Number(e.target.value))}>
                <MenuItem value={1}>FC 1</MenuItem>
                <MenuItem value={2}>FC 2</MenuItem>
                <MenuItem value={3}>FC 3</MenuItem>
                <MenuItem value={4}>FC 4</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Polling Interval (sec)" value={numVal('polling_interval_sec', 5)} onChange={(e) => setField('polling_interval_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 1, max: 86400 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Timeout (ms)" value={numVal('timeout_ms', 2000)} onChange={(e) => setField('timeout_ms', Number(e.target.value))} slotProps={{ htmlInput: { min: 200, max: 30000 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Retries" value={numVal('retries', 2)} onChange={(e) => setField('retries', Number(e.target.value))} slotProps={{ htmlInput: { min: 0, max: 10 } }} />
          </Grid>
          {showUplinkSelector}
        </>
      )}

      {protocol === 'OPC_UA' && (
        <>
          <Grid size={{ xs: 12 }}>
            <Alert severity="warning">
              Configuration schema supported only — live OPC UA runtime polling is not enabled yet.
            </Alert>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Security Policy</InputLabel>
              <Select label="Security Policy" value={strVal('security_policy', 'Basic256Sha256')} onChange={(e) => setField('security_policy', e.target.value)}>
                <MenuItem value="None">None</MenuItem>
                <MenuItem value="Basic256Sha256">Basic256Sha256</MenuItem>
                <MenuItem value="Aes128_Sha256_RsaOaep">Aes128_Sha256_RsaOaep</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Security Mode</InputLabel>
              <Select label="Security Mode" value={strVal('security_mode', 'SignAndEncrypt')} onChange={(e) => setField('security_mode', e.target.value)}>
                <MenuItem value="None">None</MenuItem>
                <MenuItem value="Sign">Sign</MenuItem>
                <MenuItem value="SignAndEncrypt">SignAndEncrypt</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Auth Type Reference</InputLabel>
              <Select label="Auth Type Reference" value={strVal('auth_type', 'certificate_ref')} onChange={(e) => setField('auth_type', e.target.value)}>
                <MenuItem value="anonymous">Anonymous</MenuItem>
                <MenuItem value="username_ref">Username Ref</MenuItem>
                <MenuItem value="certificate_ref">Certificate Ref</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Polling Interval (sec)" value={numVal('polling_interval_sec', 5)} onChange={(e) => setField('polling_interval_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 1, max: 86400 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Timeout (ms)" value={numVal('timeout_ms', 5000)} onChange={(e) => setField('timeout_ms', Number(e.target.value))} slotProps={{ htmlInput: { min: 200, max: 60000 } }} />
          </Grid>
          {showUplinkSelector}
        </>
      )}

      {protocol === 'MQTT' && (
        <>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Broker Port" value={numVal('broker_port', 8883)} onChange={(e) => setField('broker_port', Number(e.target.value))} slotProps={{ htmlInput: { min: 1, max: 65535 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>QoS Level</InputLabel>
              <Select label="QoS Level" value={numVal('qos', 1)} onChange={(e) => setField('qos', Number(e.target.value))}>
                <MenuItem value={0}>0 — At most once</MenuItem>
                <MenuItem value={1}>1 — At least once</MenuItem>
                <MenuItem value={2}>2 — Exactly once</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Keepalive (sec)" value={numVal('keepalive_seconds', 60)} onChange={(e) => setField('keepalive_seconds', Number(e.target.value))} slotProps={{ htmlInput: { min: 5, max: 3600 } }} />
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <TextField fullWidth size="small" disabled={readOnly} label="Telemetry Topic Template" placeholder="localiot/v1/devices/{device_id}/telemetry" value={strVal('telemetry_topic_template')} onChange={(e) => setField('telemetry_topic_template', e.target.value)} />
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <TextField fullWidth size="small" disabled={readOnly} label="Status Topic Template" placeholder="localiot/v1/devices/{device_id}/status" value={strVal('status_topic_template')} onChange={(e) => setField('status_topic_template', e.target.value)} />
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <TextField fullWidth size="small" disabled={readOnly} label="Command Topic Template" placeholder="localiot/v1/devices/{device_id}/commands/+" value={strVal('command_topic_template')} onChange={(e) => setField('command_topic_template', e.target.value)} />
          </Grid>
          <Grid size={{ xs: 12 }}>
            <FormControlLabel control={<Switch disabled={readOnly} checked={boolVal('use_tls', true)} onChange={(e) => setField('use_tls', e.target.checked)} />} label="Use TLS" />
          </Grid>
        </>
      )}

      {protocol === 'HTTP' && (
        <>
          <Grid size={{ xs: 12, md: 6 }}>
            <TextField fullWidth size="small" disabled={readOnly} label="Request Path Template" value={strVal('request_path_template', '/api/v1/devices/{device_id}/telemetry')} onChange={(e) => setField('request_path_template', e.target.value)} />
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Auth Method</InputLabel>
              <Select label="Auth Method" value={strVal('auth_method', 'api_key_header')} onChange={(e) => setField('auth_method', e.target.value)}>
                <MenuItem value="api_key_header">API Key Header (Operational)</MenuItem>
                <MenuItem value="bearer_ref">Bearer Ref (Schema only)</MenuItem>
                <MenuItem value="basic_ref">Basic Ref (Schema only)</MenuItem>
                <MenuItem value="mtls">mTLS (Schema only)</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Reporting Interval (sec)" value={numVal('reporting_interval_sec', 10)} onChange={(e) => setField('reporting_interval_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 1, max: 86400 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Timeout (sec)" value={numVal('timeout_sec', 10)} onChange={(e) => setField('timeout_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 1, max: 120 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Max Retries" value={numVal('retry_max_attempts', 3)} onChange={(e) => setField('retry_max_attempts', Number(e.target.value))} slotProps={{ htmlInput: { min: 0, max: 20 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Heartbeat Interval (sec)" value={numVal('heartbeat_interval_sec', 30)} onChange={(e) => setField('heartbeat_interval_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 5, max: 3600 } }} />
          </Grid>
          <Grid size={{ xs: 12 }}>
            <FormControlLabel control={<Switch disabled={readOnly} checked={boolVal('use_tls', true)} onChange={(e) => setField('use_tls', e.target.checked)} />} label="Use TLS" />
            <FormControlLabel control={<Switch disabled={readOnly} checked={boolVal('verify_tls', true)} onChange={(e) => setField('verify_tls', e.target.checked)} />} label="Verify TLS certificates" />
          </Grid>
        </>
      )}

      {protocol === 'COAP' && (
        <>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="UDP Port" value={numVal('udp_port', 5683)} onChange={(e) => setField('udp_port', Number(e.target.value))} slotProps={{ htmlInput: { min: 1, max: 65535 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" disabled={readOnly} label="Resource URI" value={strVal('resource_uri', '/telemetry')} onChange={(e) => setField('resource_uri', e.target.value)} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Security Mode</InputLabel>
              <Select label="Security Mode" value={strVal('security_mode', 'session_hmac')} onChange={(e) => setField('security_mode', e.target.value)}>
                <MenuItem value="session_hmac">Session HMAC</MenuItem>
                <MenuItem value="session_aead">Session AEAD</MenuItem>
                <MenuItem value="psk_ref">PSK Ref (Schema only)</MenuItem>
                <MenuItem value="dtls_cert">DTLS Cert (Schema only)</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Message Type</InputLabel>
              <Select label="Message Type" value={strVal('message_type', 'CON')} onChange={(e) => setField('message_type', e.target.value)}>
                <MenuItem value="CON">Confirmable (CON)</MenuItem>
                <MenuItem value="NON">Non-confirmable (NON)</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="ACK Timeout (sec)" value={numVal('ack_timeout_sec', 2)} onChange={(e) => setField('ack_timeout_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 0.5, max: 30, step: 0.5 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Max Retransmits" value={numVal('max_retransmits', 4)} onChange={(e) => setField('max_retransmits', Number(e.target.value))} slotProps={{ htmlInput: { min: 0, max: 10 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Reporting Interval (sec)" value={numVal('reporting_interval_sec', 10)} onChange={(e) => setField('reporting_interval_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 1, max: 86400 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 3 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Heartbeat Interval (sec)" value={numVal('heartbeat_interval_sec', 30)} onChange={(e) => setField('heartbeat_interval_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 5, max: 3600 } }} />
          </Grid>
        </>
      )}

      {protocol === 'WEBSOCKET' && (
        <>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Direction</InputLabel>
              <Select label="Direction" value={strVal('direction', 'inbound')} onChange={(e) => setField('direction', e.target.value)}>
                <MenuItem value="inbound">Inbound</MenuItem>
                <MenuItem value="bidirectional">Bidirectional</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <FormControl fullWidth size="small" disabled={readOnly}>
              <InputLabel>Auth Method</InputLabel>
              <Select label="Auth Method" value={strVal('auth_method', 'ticket')} onChange={(e) => setField('auth_method', e.target.value)}>
                <MenuItem value="ticket">Session Ticket</MenuItem>
                <MenuItem value="api_key_header">API Key Header</MenuItem>
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Reconnect Interval (sec)" value={numVal('reconnect_interval_sec', 5)} onChange={(e) => setField('reconnect_interval_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 1, max: 3600 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="Heartbeat Interval (sec)" value={numVal('heartbeat_interval_sec', 30)} onChange={(e) => setField('heartbeat_interval_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 5, max: 3600 } }} />
          </Grid>
          <Grid size={{ xs: 12, sm: 6, md: 4 }}>
            <TextField fullWidth size="small" type="number" disabled={readOnly} label="ACK Timeout (sec)" value={numVal('ack_timeout_sec', 5)} onChange={(e) => setField('ack_timeout_sec', Number(e.target.value))} slotProps={{ htmlInput: { min: 1, max: 60 } }} />
          </Grid>
          <Grid size={{ xs: 12 }}>
            <FormControlLabel control={<Switch disabled={readOnly} checked={boolVal('verify_tls', true)} onChange={(e) => setField('verify_tls', e.target.checked)} />} label="Verify TLS certificates" />
          </Grid>
        </>
      )}
    </Grid>
  );
};
