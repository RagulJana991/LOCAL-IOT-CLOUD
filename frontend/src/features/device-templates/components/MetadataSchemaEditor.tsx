import { useState, type FC } from 'react';
import {
  Alert,
  Button,
  FormControl,
  FormControlLabel,
  IconButton,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  Stack,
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
import { Add as AddIcon, DeleteOutlined as DeleteIcon } from '@mui/icons-material';
import type { MetadataPropertySchema, TemplateMetadataSchema } from '../types';
import {
  isSecretFieldName,
  validateMetadataSchemaDraft,
} from '../utils/templateValidation';

interface MetadataSchemaEditorProps {
  value: TemplateMetadataSchema | null;
  onChange: (next: TemplateMetadataSchema | null) => void;
  readOnly?: boolean;
}

const PROPERTY_TYPES = ['string', 'number', 'integer', 'boolean'] as const;

export const MetadataSchemaEditor: FC<MetadataSchemaEditorProps> = ({
  value,
  onChange,
  readOnly = false,
}) => {
  const [newName, setNewName] = useState('');
  const [newType, setNewType] = useState<(typeof PROPERTY_TYPES)[number]>('string');
  const [newDesc, setNewDesc] = useState('');
  const [newRequired, setNewRequired] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  const properties = value?.properties ?? {};
  const requiredList = value?.required ?? [];
  const validationErrors = validateMetadataSchemaDraft(value);

  const handleAdd = () => {
    const clean = newName.trim();
    if (!clean) {
      setLocalError('Property name is required.');
      return;
    }
    if (isSecretFieldName(clean)) {
      setLocalError(`Secret or credential field '${clean}' is forbidden in template metadata schemas.`);
      return;
    }
    if (clean in properties) {
      setLocalError(`Field '${clean}' already exists.`);
      return;
    }
    setLocalError(null);
    const nextProps: Record<string, MetadataPropertySchema> = {
      ...properties,
      [clean]: {
        type: newType,
        ...(newDesc.trim() ? { description: newDesc.trim() } : {}),
      },
    };
    const nextRequired = newRequired ? [...requiredList, clean] : requiredList;
    onChange({
      type: 'object',
      properties: nextProps,
      ...(nextRequired.length > 0 ? { required: nextRequired } : {}),
    });
    setNewName('');
    setNewDesc('');
    setNewRequired(false);
  };

  const handleRemove = (name: string) => {
    const nextProps = { ...properties };
    delete nextProps[name];
    const nextRequired = requiredList.filter((r) => r !== name);
    if (Object.keys(nextProps).length === 0) {
      onChange(null);
    } else {
      onChange({
        type: 'object',
        properties: nextProps,
        ...(nextRequired.length > 0 ? { required: nextRequired } : {}),
      });
    }
  };

  const handleQuickPreset = (name: string, type: (typeof PROPERTY_TYPES)[number], description: string) => {
    if (readOnly || name in properties) return;
    onChange({
      type: 'object',
      properties: { ...properties, [name]: { type, description } },
      ...(requiredList.length > 0 ? { required: requiredList } : {}),
    });
  };

  return (
    <Paper variant="outlined" sx={{ p: 2.5 }}>
      <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 0.5 }}>
        Deployment Metadata Schema
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        Define the metadata fields that operators can supply per device later (for example{' '}
        <code>serial_number</code> or <code>installation_location</code>). Actual device-specific
        values and secrets must never be stored in the template.
      </Typography>

      {!readOnly && (
        <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap', mb: 2 }}>
          <Button
            size="small"
            variant="outlined"
            disabled={'serial_number' in properties}
            onClick={() => handleQuickPreset('serial_number', 'string', 'Equipment serial number')}
          >
            + serial_number
          </Button>
          <Button
            size="small"
            variant="outlined"
            disabled={'installation_location' in properties}
            onClick={() => handleQuickPreset('installation_location', 'string', 'Plant zone or bay')}
          >
            + installation_location
          </Button>
          <Button
            size="small"
            variant="outlined"
            disabled={'asset_tag' in properties}
            onClick={() => handleQuickPreset('asset_tag', 'string', 'Internal asset tracking code')}
          >
            + asset_tag
          </Button>
        </Stack>
      )}

      {!readOnly && (
        <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5} sx={{ alignItems: { md: 'center' }, mb: 2 }}>
          <TextField
            size="small"
            label="Field Name"
            placeholder="e.g., nozzle_diameter_mm"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            sx={{ minWidth: 180 }}
          />
          <FormControl size="small" sx={{ minWidth: 130 }}>
            <InputLabel>Type</InputLabel>
            <Select
              label="Type"
              value={newType}
              onChange={(e) => setNewType(e.target.value as (typeof PROPERTY_TYPES)[number])}
            >
              {PROPERTY_TYPES.map((t) => (
                <MenuItem key={t} value={t}>{t}</MenuItem>
              ))}
            </Select>
          </FormControl>
          <TextField
            size="small"
            fullWidth
            label="Description"
            value={newDesc}
            onChange={(e) => setNewDesc(e.target.value)}
          />
          <FormControlLabel
            control={
              <Switch size="small" checked={newRequired} onChange={(e) => setNewRequired(e.target.checked)} />
            }
            label="Required"
            sx={{ whiteSpace: 'nowrap' }}
          />
          <Button variant="outlined" startIcon={<AddIcon />} onClick={handleAdd} sx={{ whiteSpace: 'nowrap' }}>
            Add
          </Button>
        </Stack>
      )}

      {(localError || validationErrors.length > 0) && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {localError && <div>{localError}</div>}
          {validationErrors.map((e) => (
            <div key={e}>{e}</div>
          ))}
        </Alert>
      )}

      {Object.keys(properties).length === 0 ? (
        <Typography variant="body2" color="text.secondary">
          No metadata fields defined yet.
        </Typography>
      ) : (
        <TableContainer component={Paper} variant="outlined">
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 700 }}>Field</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Type</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Required</TableCell>
                <TableCell sx={{ fontWeight: 700 }}>Description</TableCell>
                {!readOnly && <TableCell align="right" sx={{ fontWeight: 700 }}>Remove</TableCell>}
              </TableRow>
            </TableHead>
            <TableBody>
              {Object.entries(properties).map(([name, spec]) => (
                <TableRow key={name}>
                  <TableCell sx={{ fontFamily: '"IBM Plex Mono", monospace', fontWeight: 600 }}>
                    {name}
                  </TableCell>
                  <TableCell>{String(spec.type ?? 'string')}</TableCell>
                  <TableCell>{requiredList.includes(name) ? 'Yes' : 'Optional'}</TableCell>
                  <TableCell>{spec.description || '—'}</TableCell>
                  {!readOnly && (
                    <TableCell align="right">
                      <IconButton size="small" color="error" onClick={() => handleRemove(name)}>
                        <DeleteIcon fontSize="small" />
                      </IconButton>
                    </TableCell>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Paper>
  );
};
