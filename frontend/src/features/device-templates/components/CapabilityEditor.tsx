import { useState, type FC } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  Paper,
  Stack,
  TextField,
  Typography,
} from '@mui/material';
import { Add as AddIcon } from '@mui/icons-material';
import type { TemplateCapability } from '../types';
import { getCapabilityKey } from '../utils/templateFormatting';
import { CAPABILITY_KEY_RE, isSecretFieldName } from '../utils/templateValidation';

const PRESET_CAPABILITIES = [
  'TELEMETRY',
  'HEARTBEAT',
  'DEVICE_STATUS',
  'REMOTE_COMMANDS',
  'DIAGNOSTICS',
];

interface CapabilityEditorProps {
  value: TemplateCapability[];
  onChange: (next: TemplateCapability[]) => void;
  readOnly?: boolean;
}

export const CapabilityEditor: FC<CapabilityEditorProps> = ({
  value,
  onChange,
  readOnly = false,
}) => {
  const [customKey, setCustomKey] = useState('');
  const [error, setError] = useState<string | null>(null);

  const selectedKeys = new Set(value.map(getCapabilityKey));

  const togglePreset = (key: string) => {
    if (readOnly) return;
    if (selectedKeys.has(key)) {
      onChange(value.filter((c) => getCapabilityKey(c) !== key));
    } else {
      onChange([...value, key]);
    }
  };

  const handleAddCustom = () => {
    const cleaned = customKey.trim().toUpperCase();
    if (!CAPABILITY_KEY_RE.test(cleaned)) {
      setError('Use uppercase letters, digits, ., _, :, or - (max 60 chars).');
      return;
    }
    if (isSecretFieldName(cleaned)) {
      setError('Secret or credential names are not allowed as capabilities.');
      return;
    }
    if (selectedKeys.has(cleaned)) {
      setError(`Capability '${cleaned}' is already added.`);
      return;
    }
    setError(null);
    onChange([...value, cleaned]);
    setCustomKey('');
  };

  return (
    <Paper variant="outlined" sx={{ p: 2.5 }}>
      <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 0.5 }}>
        Capabilities
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        Declare reusable equipment capabilities. These describe supported template features without
        enabling live runtime control automatically.
      </Typography>

      <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1, fontWeight: 600 }}>
        Quick Presets
      </Typography>
      <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', mb: 2.5 }}>
        {PRESET_CAPABILITIES.map((key) => {
          const active = selectedKeys.has(key);
          return (
            <Chip
              key={key}
              label={key}
              color={active ? 'primary' : 'default'}
              variant={active ? 'filled' : 'outlined'}
              onClick={readOnly ? undefined : () => togglePreset(key)}
              sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 600 }}
            />
          );
        })}
      </Stack>

      {!readOnly && (
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1} sx={{ mb: 2 }}>
          <TextField
            size="small"
            fullWidth
            label="Custom Capability Identifier"
            placeholder="e.g., FIRMWARE_REPORTING"
            value={customKey}
            onChange={(e) => setCustomKey(e.target.value.toUpperCase())}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault();
                handleAddCustom();
              }
            }}
          />
          <Button variant="outlined" startIcon={<AddIcon />} onClick={handleAddCustom} sx={{ whiteSpace: 'nowrap' }}>
            Add
          </Button>
        </Stack>
      )}

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

      <Box>
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mb: 1, fontWeight: 600 }}>
          Selected ({value.length})
        </Typography>
        {value.length === 0 ? (
          <Typography variant="body2" color="text.secondary">
            No capabilities declared.
          </Typography>
        ) : (
          <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }}>
            {value.map((cap) => {
              const key = getCapabilityKey(cap);
              return (
                <Chip
                  key={key}
                  label={key}
                  onDelete={readOnly ? undefined : () => onChange(value.filter((c) => getCapabilityKey(c) !== key))}
                  sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 600 }}
                />
              );
            })}
          </Stack>
        )}
      </Box>
    </Paper>
  );
};
