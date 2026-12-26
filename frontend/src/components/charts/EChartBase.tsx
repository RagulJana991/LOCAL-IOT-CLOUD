import React from 'react';
import ReactECharts from 'echarts-for-react';
import type { EChartsReactProps } from 'echarts-for-react';
import { useTheme } from '@mui/material/styles';

export interface EChartBaseProps extends EChartsReactProps {
  height?: number | string;
}

/**
 * A reusable wrapper around ECharts that automatically applies
 * Material-UI theme aesthetics and responsive sizing.
 */
export const EChartBase: React.FC<EChartBaseProps> = ({
  height = 300,
  style,
  option,
  ...props
}) => {
  const theme = useTheme();
  
  // Inject theme defaults into the user's options
  const defaultOption = {
    backgroundColor: 'transparent',
    color: ['#2563EB', '#06B6D4', '#16A34A', '#D97706', '#667085'],
    textStyle: {
      fontFamily: theme.typography.fontFamily,
      color: theme.palette.text.primary,
    },
    tooltip: {
      backgroundColor: theme.palette.background.paper,
      borderColor: theme.palette.divider,
      borderWidth: 1,
      confine: true,
      extraCssText: 'box-shadow: 0 4px 12px rgba(16, 24, 40, 0.08); border-radius: 8px; padding: 10px; z-index: 1000;',
      textStyle: {
        color: theme.palette.text.primary,
        fontSize: 12,
        fontWeight: 500,
      },
      ...option?.tooltip,
    },
    grid: {
      top: 40,
      right: 25,
      bottom: 25,
      left: 30,
      containLabel: true,
      ...option?.grid,
    },
    xAxis: option?.xAxis ? {
      ...option.xAxis,
      axisLine: { lineStyle: { color: theme.palette.divider }, ...option.xAxis?.axisLine },
      axisLabel: { color: theme.palette.text.secondary, ...option.xAxis?.axisLabel },
      splitLine: { show: false, ...option.xAxis?.splitLine },
    } : undefined,
    yAxis: option?.yAxis ? {
      ...option.yAxis,
      axisLine: { show: false, ...option.yAxis?.axisLine },
      axisLabel: { color: theme.palette.text.secondary, ...option.yAxis?.axisLabel },
      splitLine: {
        lineStyle: { color: theme.palette.divider, type: 'dashed' },
        ...option.yAxis?.splitLine,
      },
    } : undefined,
  };

  const finalOption = { ...option, ...defaultOption };

  return (
    <ReactECharts
      option={finalOption}
      style={{ height, width: '100%', ...style }}
      theme={theme.palette.mode === 'dark' ? 'dark' : undefined}
      {...props}
    />
  );
};
