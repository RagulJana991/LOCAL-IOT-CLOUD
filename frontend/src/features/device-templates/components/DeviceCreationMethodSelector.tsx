import type { FC } from 'react';
import { Card, CardActionArea, Grid, Typography } from '@mui/material';
import { alpha, useTheme } from '@mui/material/styles';
import { LayersOutlined as TemplateIcon, Tune as ManualIcon } from '@mui/icons-material';

export type DeviceCreationMethod = 'MANUAL' | 'TEMPLATE';

interface DeviceCreationMethodSelectorProps {
  value: DeviceCreationMethod;
  onChange: (next: DeviceCreationMethod) => void;
}

export const DeviceCreationMethodSelector: FC<DeviceCreationMethodSelectorProps> = ({
  value,
  onChange,
}) => {
  const theme = useTheme();
  const options: Array<{ id: DeviceCreationMethod; title: string; description: string; icon: typeof ManualIcon }> = [
    {
      id: 'MANUAL',
      title: 'Configure Manually',
      description: 'Create a device using the standard manual form and add sensors individually later.',
      icon: ManualIcon,
    },
    {
      id: 'TEMPLATE',
      title: 'Create From Template',
      description: 'Inherit validated sensors, protocol defaults, register mappings, and capabilities from a published template.',
      icon: TemplateIcon,
    },
  ];

  return (
    <Grid container spacing={2}>
      {options.map((opt) => {
        const Icon = opt.icon;
        const selected = value === opt.id;
        return (
          <Grid key={opt.id} size={{ xs: 12, sm: 6 }}>
            <Card
              variant="outlined"
              sx={{
                height: '100%',
                borderColor: selected ? theme.palette.primary.main : undefined,
                bgcolor: selected ? alpha(theme.palette.primary.main, 0.08) : undefined,
              }}
            >
              <CardActionArea
                onClick={() => onChange(opt.id)}
                sx={{ p: 2.5, height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'flex-start', justifyContent: 'flex-start' }}
              >
                <Icon color={selected ? 'primary' : 'action'} sx={{ mb: 1 }} />
                <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 0.5 }}>
                  {opt.title}
                </Typography>
                <Typography variant="body2" color="text.secondary">
                  {opt.description}
                </Typography>
              </CardActionArea>
            </Card>
          </Grid>
        );
      })}
    </Grid>
  );
};
