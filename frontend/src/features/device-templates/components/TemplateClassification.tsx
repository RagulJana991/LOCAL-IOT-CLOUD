import type { FC } from 'react';
import {
  Alert,
  Box,
  Card,
  CardActionArea,
  FormControl,
  Grid,
  InputLabel,
  MenuItem,
  Select,
  Typography,
} from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import type {
  ConnectivityProtocol,
  GatewayTransportProtocol,
  ManagementMethod,
  TemplateCategory,
} from '../types';
import {
  CONNECTIVITY_PROTOCOL_OPTIONS,
  GATEWAY_TRANSPORT_OPTIONS,
  MANAGEMENT_METHOD_OPTIONS,
  TEMPLATE_CATEGORY_OPTIONS,
  isIndustrialProtocol,
} from '../utils/templateFormatting';

export interface ClassificationValue {
  deviceCategory: TemplateCategory;
  managementMethod: ManagementMethod;
  connectivityProtocol: ConnectivityProtocol;
  gatewayTransportProtocol: GatewayTransportProtocol | '';
  versionLabel: string;
}

interface TemplateClassificationProps {
  value: ClassificationValue;
  onChange: (next: ClassificationValue) => void;
  disabled?: boolean;
}

export const TemplateClassification: FC<TemplateClassificationProps> = ({
  value,
  onChange,
  disabled = false,
}) => {
  const theme = useTheme();
  const selectedProtocolInfo = CONNECTIVITY_PROTOCOL_OPTIONS.find(
    (p) => p.value === value.connectivityProtocol
  );

  return (
    <Grid container spacing={2.5}>
      <Grid size={{ xs: 12 }}>
        <Typography variant="h6" sx={{ fontWeight: 700, mb: 0.5 }}>
          Device Classification
        </Typography>
        <Typography variant="body2" color="text.secondary">
          Select the equipment category, management workflow, southbound equipment protocol, and
          optional northbound gateway uplink transport.
        </Typography>
      </Grid>

      <Grid size={{ xs: 12 }}>
        <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1.25 }}>
          Device Category
        </Typography>
        <Grid container spacing={1.5}>
          {TEMPLATE_CATEGORY_OPTIONS.map((cat) => {
            const selected = value.deviceCategory === cat.value;
            return (
              <Grid key={cat.value} size={{ xs: 12, sm: 6, md: 4 }}>
                <Card
                  variant="outlined"
                  sx={{
                    height: '100%',
                    borderColor: selected ? theme.palette.primary.main : undefined,
                    bgcolor: selected ? alpha(theme.palette.primary.main, 0.08) : undefined,
                  }}
                >
                  <CardActionArea
                    disabled={disabled}
                    sx={{ p: 1.75, height: '100%', alignItems: 'flex-start', display: 'flex', flexDirection: 'column', justifyContent: 'flex-start' }}
                    onClick={() => onChange({ ...value, deviceCategory: cat.value })}
                  >
                    <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>
                      {cat.label}
                    </Typography>
                    <Typography variant="caption" color="text.secondary" sx={{ mt: 0.5 }}>
                      {cat.description}
                    </Typography>
                  </CardActionArea>
                </Card>
              </Grid>
            );
          })}
        </Grid>
      </Grid>

      <Grid size={{ xs: 12, md: 6 }}>
        <FormControl fullWidth size="small" disabled={disabled}>
          <InputLabel>Management Method</InputLabel>
          <Select
            label="Management Method"
            value={value.managementMethod}
            onChange={(e) =>
              onChange({ ...value, managementMethod: e.target.value as ManagementMethod })
            }
          >
            {MANAGEMENT_METHOD_OPTIONS.map((m) => (
              <MenuItem key={m.value} value={m.value}>
                <Box>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>
                    {m.label}
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    {m.description}
                  </Typography>
                </Box>
              </MenuItem>
            ))}
          </Select>
        </FormControl>
      </Grid>

      <Grid size={{ xs: 12, md: 6 }}>
        <FormControl fullWidth size="small" disabled={disabled}>
          <InputLabel>Equipment Connectivity Protocol</InputLabel>
          <Select
            label="Equipment Connectivity Protocol"
            value={value.connectivityProtocol}
            onChange={(e) => {
              const nextProto = e.target.value as ConnectivityProtocol;
              onChange({
                ...value,
                connectivityProtocol: nextProto,
                gatewayTransportProtocol: isIndustrialProtocol(nextProto)
                  ? value.gatewayTransportProtocol || 'MQTT'
                  : '',
              });
            }}
          >
            {CONNECTIVITY_PROTOCOL_OPTIONS.map((p) => (
              <MenuItem key={p.value} value={p.value}>
                {p.label}
              </MenuItem>
            ))}
          </Select>
        </FormControl>
      </Grid>

      <Grid size={{ xs: 12, md: 6 }}>
        <FormControl fullWidth size="small" disabled={disabled}>
          <InputLabel>Gateway Transport Protocol (Optional Uplink)</InputLabel>
          <Select
            label="Gateway Transport Protocol (Optional Uplink)"
            value={value.gatewayTransportProtocol}
            onChange={(e) =>
              onChange({
                ...value,
                gatewayTransportProtocol: e.target.value as GatewayTransportProtocol | '',
              })
            }
          >
            <MenuItem value="">None (direct device protocol)</MenuItem>
            {GATEWAY_TRANSPORT_OPTIONS.map((g) => (
              <MenuItem key={g.value} value={g.value}>
                {g.label}
              </MenuItem>
            ))}
          </Select>
        </FormControl>
      </Grid>

      {selectedProtocolInfo && (
        <Grid size={{ xs: 12 }}>
          <Alert severity={selectedProtocolInfo.value === 'MODBUS_RTU' || selectedProtocolInfo.value === 'OPC_UA' ? 'warning' : 'info'}>
            <strong>{selectedProtocolInfo.label}:</strong> {selectedProtocolInfo.runtimeNote}
          </Alert>
        </Grid>
      )}
    </Grid>
  );
};
