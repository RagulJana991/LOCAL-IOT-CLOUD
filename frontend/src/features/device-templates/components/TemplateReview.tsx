import type { FC } from 'react';
import {
  Alert,
  Box,
  Chip,
  Divider,
  Grid,
  Paper,
  Stack,
  Typography,
} from '@mui/material';
import type {
  TemplateCapability,
  TemplateMetadataSchema,
  TemplateSensorCreatePayload,
} from '../types';
import {
  formatProtocolLabel,
  getCapabilityKey,
  isModbusProtocol,
} from '../utils/templateFormatting';
import {
  analyzeRegisterAllocations,
  countAllocatedRegisters,
} from '../utils/templateValidation';
import type { ClassificationValue } from './TemplateClassification';
import type { GeneralInfoValue } from './TemplateGeneralInfo';
import { ProtocolChip, TemplateStatusChip } from './TemplateStatusChip';

interface TemplateReviewProps {
  general: GeneralInfoValue;
  projectName?: string;
  classification: ClassificationValue;
  protocolConfig: Record<string, unknown>;
  sensors: TemplateSensorCreatePayload[];
  capabilities: TemplateCapability[];
  metadataSchema: TemplateMetadataSchema | null;
  validationIssues: string[];
}

export const TemplateReview: FC<TemplateReviewProps> = ({
  general,
  projectName,
  classification,
  protocolConfig,
  sensors,
  capabilities,
  metadataSchema,
  validationIssues,
}) => {
  const registerCount = countAllocatedRegisters(sensors);
  const banks = isModbusProtocol(classification.connectivityProtocol)
    ? analyzeRegisterAllocations(sensors)
    : [];
  const registerConflicts = banks.flatMap((b) => b.conflicts);
  const allIssues = [...validationIssues, ...registerConflicts];
  const metaFieldCount = Object.keys(metadataSchema?.properties ?? {}).length;

  const summaryRows: Array<[string, string]> = [
    ['Template Code', general.code || '—'],
    ['Project', projectName || general.projectId || '—'],
    ['Category', classification.deviceCategory],
    ['Management Method', classification.managementMethod],
    ['Equipment Protocol', classification.connectivityProtocol],
    ['Gateway Uplink', classification.gatewayTransportProtocol || 'None'],
    ['Manufacturer / Model', [general.manufacturer, general.model].filter(Boolean).join(' · ') || '—'],
    ['Sensors', String(sensors.length)],
    ['Allocated Registers', String(registerCount)],
    ['Capabilities', String(capabilities.length)],
    ['Metadata Fields', String(metaFieldCount)],
    ['Version', `v${classification.versionLabel || '1.0.0'}`],
  ];

  return (
    <Stack spacing={2.5}>
      <Box>
        <Typography variant="h6" sx={{ fontWeight: 700, mb: 0.5 }}>
          Review &amp; Publish
        </Typography>
        <Typography variant="body2" color="text.secondary">
          Verify your configuration summary before saving as a DRAFT or publishing an immutable
          snapshot.
        </Typography>
      </Box>

      {allIssues.length > 0 ? (
        <Alert severity="error">
          <strong>Resolve the following issues before publishing:</strong>
          <ul style={{ margin: '6px 0 0', paddingLeft: 20 }}>
            {allIssues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        </Alert>
      ) : (
        <Alert severity="success">
          Configuration passes client-side schema, security, and register allocation checks. You can
          save as a DRAFT or publish immediately.
        </Alert>
      )}

      <Paper variant="outlined" sx={{ p: 3 }}>
        <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 1, mb: 2 }}>
          <Box>
            <Typography variant="h6" sx={{ fontWeight: 700 }}>
              {general.name || 'Untitled Template'}
            </Typography>
            <Typography variant="caption" sx={{ fontFamily: '"IBM Plex Mono", monospace', color: 'text.secondary' }}>
              {general.code || 'NO-CODE'}
            </Typography>
          </Box>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <ProtocolChip protocol={classification.connectivityProtocol} />
            <TemplateStatusChip status="DRAFT" />
          </Stack>
        </Stack>
        <Divider sx={{ mb: 2 }} />
        <Grid container spacing={1.5}>
          {summaryRows.map(([label, val]) => (
            <Grid key={label} size={{ xs: 12, sm: 6, md: 4 }}>
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>
                {label}
              </Typography>
              <Typography variant="body2" sx={{ fontWeight: 600 }}>
                {val}
              </Typography>
            </Grid>
          ))}
        </Grid>
      </Paper>

      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 6 }}>
          <Paper variant="outlined" sx={{ p: 2, height: '100%' }}>
            <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
              Protocol Defaults ({formatProtocolLabel(classification.connectivityProtocol)})
            </Typography>
            <Box
              component="pre"
              sx={{
                m: 0,
                fontSize: '12px',
                fontFamily: '"IBM Plex Mono", monospace',
                overflowX: 'auto',
                color: 'text.secondary',
              }}
            >
              {JSON.stringify(protocolConfig, null, 2)}
            </Box>
          </Paper>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <Paper variant="outlined" sx={{ p: 2, height: '100%' }}>
            <Typography variant="subtitle2" sx={{ fontWeight: 700, mb: 1 }}>
              Capabilities &amp; Sensors
            </Typography>
            <Stack direction="row" spacing={0.75} useFlexGap sx={{ flexWrap: 'wrap', mb: 1.5 }}>
              {capabilities.length === 0 ? (
                <Typography variant="caption" color="text.secondary">No capabilities declared.</Typography>
              ) : (
                capabilities.map((cap) => (
                  <Chip key={getCapabilityKey(cap)} size="small" label={getCapabilityKey(cap)} />
                ))
              )}
            </Stack>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 0.5 }}>
              Sensors ({sensors.length})
            </Typography>
            <Stack direction="row" spacing={0.75} useFlexGap sx={{ flexWrap: 'wrap' }}>
              {sensors.length === 0 ? (
                <Typography variant="caption" color="text.secondary">No sensors added.</Typography>
              ) : (
                sensors.map((s) => (
                  <Chip
                    key={s.code}
                    size="small"
                    variant="outlined"
                    label={`${s.code}${s.unit ? ` (${s.unit})` : ''}`}
                    sx={{ fontFamily: '"IBM Plex Mono", monospace' }}
                  />
                ))
              )}
            </Stack>
          </Paper>
        </Grid>
      </Grid>
    </Stack>
  );
};
