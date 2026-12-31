import type { FC } from 'react';
import { Alert, Box, Chip, Paper, Stack, Typography } from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import type { ModbusRegisterMapping } from '../types';
import { formatRegisterAddress } from '../utils/templateFormatting';
import { analyzeRegisterAllocations } from '../utils/templateValidation';

interface RegisterAllocationViewProps {
  sensors: Array<{ code: string; register_mapping?: ModbusRegisterMapping | null }>;
}

export const RegisterAllocationView: FC<RegisterAllocationViewProps> = ({ sensors }) => {
  const theme = useTheme();
  const banks = analyzeRegisterAllocations(sensors);

  if (banks.length === 0) {
    return (
      <Paper variant="outlined" sx={{ p: 3, textAlign: 'center' }}>
        <Typography variant="body2" color="text.secondary">
          No Modbus register mappings configured yet. Add register mappings to visualize slot
          allocation and detect conflicts.
        </Typography>
      </Paper>
    );
  }

  return (
    <Stack spacing={2.5}>
      {banks.map((bank) => (
        <Paper key={`${bank.unitId}:${bank.functionCode}`} variant="outlined" sx={{ p: 2 }}>
          <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 1.5, flexWrap: 'wrap', gap: 1 }}>
            <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>
              Unit {bank.unitId} · Function Code {bank.functionCode}
            </Typography>
            <Stack direction="row" spacing={1}>
              <Chip size="small" label={`${bank.occupiedCount} register(s) allocated`} />
              {bank.conflicts.length > 0 ? (
                <Chip size="small" color="error" label={`${bank.conflicts.length} conflict(s)`} />
              ) : (
                <Chip size="small" color="success" variant="outlined" label="No overlaps" />
              )}
            </Stack>
          </Stack>

          {bank.conflicts.length > 0 && (
            <Alert severity="error" sx={{ mb: 1.5 }}>
              {bank.conflicts.map((msg) => (
                <div key={msg}>{msg}</div>
              ))}
            </Alert>
          )}

          <Box
            sx={{
              fontFamily: '"IBM Plex Mono", monospace',
              border: `1px solid ${theme.palette.divider}`,
              borderRadius: 1.5,
              overflow: 'hidden',
            }}
          >
            {bank.slots.map((slot) => {
              const bg = slot.conflict
                ? alpha(theme.palette.error.main, 0.14)
                : slot.sensorCode
                ? alpha(theme.palette.info.main, slot.count === 2 ? 0.14 : 0.08)
                : 'transparent';
              const accent = slot.conflict
                ? theme.palette.error.main
                : slot.sensorCode
                ? theme.palette.info.main
                : theme.palette.text.disabled;

              return (
                <Box
                  key={slot.address}
                  sx={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    px: 1.5,
                    py: 0.7,
                    bgcolor: bg,
                    borderBottom: `1px solid ${theme.palette.divider}`,
                    borderLeft: `3px solid ${accent}`,
                    '&:last-of-type': { borderBottom: 'none' },
                  }}
                >
                  <Stack direction="row" spacing={2} sx={{ alignItems: 'center', minWidth: 0 }}>
                    <Typography
                      variant="caption"
                      sx={{
                        fontFamily: '"IBM Plex Mono", monospace',
                        fontWeight: 700,
                        color: 'text.secondary',
                        minWidth: 44,
                      }}
                    >
                      {formatRegisterAddress(slot.address)}
                    </Typography>
                    <Typography
                      variant="caption"
                      noWrap
                      sx={{
                        fontFamily: '"IBM Plex Mono", monospace',
                        fontWeight: slot.sensorCode ? 700 : 400,
                        color: slot.conflict
                          ? theme.palette.error.main
                          : slot.sensorCode
                          ? 'text.primary'
                          : 'text.disabled',
                      }}
                    >
                      {slot.sensorCode ?? 'Available'}
                      {slot.part === 'start' ? ' ───┐' : ''}
                      {slot.part === 'middle' ? ' ───┤' : ''}
                      {slot.part === 'end' ? ' ───┘' : ''}
                    </Typography>
                  </Stack>

                  <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                    {slot.conflict && (
                      <Typography variant="caption" color="error" sx={{ fontWeight: 700 }}>
                        CONFLICT
                      </Typography>
                    )}
                    {slot.dataType && !slot.conflict && (slot.part === 'single' || slot.part === 'end') && (
                      <Chip
                        size="small"
                        variant="outlined"
                        label={slot.dataType.toUpperCase()}
                        sx={{ height: 20, fontSize: '10px', fontFamily: '"IBM Plex Mono", monospace' }}
                      />
                    )}
                  </Stack>
                </Box>
              );
            })}
          </Box>
        </Paper>
      ))}
    </Stack>
  );
};
