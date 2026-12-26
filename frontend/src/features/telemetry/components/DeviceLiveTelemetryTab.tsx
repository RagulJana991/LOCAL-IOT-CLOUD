import React, { useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Clock,
  Download,
  Loader2,
  Wifi,
  WifiOff,
} from 'lucide-react';
import dayjs from 'dayjs';
import relativeTime from 'dayjs/plugin/relativeTime';
import { useSnackbar } from 'notistack';
import {
  AdvancedTelemetryPanel,
  type SensorDescriptor,
  type TelemetryReading,
} from '../advanced';
import { useSensorsQuery } from '../../sensors/hooks/useSensors';
import { reportsApi } from '../../reports/api/reports';
import {
  useLatestTelemetryQuery,
  useTelemetryHistoryQuery,
  useTelemetryStream,
} from '../hooks/useTelemetry';
import type { TelemetryLatest } from '../types';
import type { WsConnectionState } from '../../../services/websocket/websocket';
import { exportTelemetryToCSV } from '../utils/export';

dayjs.extend(relativeTime);

interface DeviceLiveTelemetryTabProps {
  deviceId: string;
  deviceCode?: string;
}

const TIME_RANGES = [
  { id: '-15m', label: '15m', daysBack: null },
  { id: '-1h', label: '1h', daysBack: null },
  { id: '-6h', label: '6h', daysBack: null },
  { id: '-24h', label: '24h', daysBack: 1 },
  { id: '-7d', label: '7d', daysBack: 7 },
  { id: '-30d', label: '30d', daysBack: 30 },
  { id: 'all', label: 'All History', daysBack: null },
] as const;

function mapStreamState(state: WsConnectionState): 'connected' | 'connecting' | 'disconnected' | 'unknown' {
  switch (state) {
    case 'connected':
      return 'connected';
    case 'connecting':
    case 'reconnecting':
      return 'connecting';
    case 'disconnected':
    case 'error':
      return 'disconnected';
    default:
      return 'unknown';
  }
}

function formatConnectionBadge(state: WsConnectionState): {
  label: string;
  dotClass: string;
  pillClass: string;
  online: boolean;
} {
  switch (state) {
    case 'connected':
      return {
        label: 'LIVE · Connected',
        dotClass: 'bg-[#39FF88]',
        pillClass: 'bg-[#101828] text-[#39FF88] border-[#39FF88]/40',
        online: true,
      };
    case 'connecting':
    case 'reconnecting':
      return {
        label: state === 'reconnecting' ? 'Reconnecting…' : 'Connecting…',
        dotClass: 'bg-amber-400 animate-pulse',
        pillClass: 'bg-amber-50 text-amber-800 border-amber-200',
        online: false,
      };
    case 'error':
      return {
        label: 'Stream Error',
        dotClass: 'bg-rose-500',
        pillClass: 'bg-rose-50 text-rose-700 border-rose-200',
        online: false,
      };
    default:
      return {
        label: 'Disconnected',
        dotClass: 'bg-slate-400',
        pillClass: 'bg-slate-100 text-slate-600 border-slate-200',
        online: false,
      };
  }
}

export const DeviceLiveTelemetryTab: React.FC<DeviceLiveTelemetryTabProps> = ({
  deviceId,
  deviceCode,
}) => {
  const { enqueueSnackbar } = useSnackbar();
  const [timeRange, setTimeRange] = useState<string>('-1h');
  const [customStart, setCustomStart] = useState<string>('');
  const [customEnd, setCustomEnd] = useState<string>('');
  const [useCustomRange, setUseCustomRange] = useState<boolean>(false);
  const [exportingFormat, setExportingFormat] = useState<'excel' | 'csv' | null>(null);

  const { data: sensorsData } = useSensorsQuery(deviceId, 1, 200, {});
  const {
    data: latestData,
    isLoading: isLatestLoading,
    isError: isLatestError,
    error: latestError,
    refetch: refetchLatest,
  } = useLatestTelemetryQuery(deviceId);

  const historyParams = useMemo(() => {
    const start_time =
      useCustomRange && customStart ? new Date(customStart).toISOString() : timeRange;
    const end_time =
      useCustomRange && customEnd ? new Date(customEnd).toISOString() : 'now()';

    return {
      start_time,
      end_time,
    };
  }, [timeRange, customStart, customEnd, useCustomRange]);

  const {
    data: historyData,
    isLoading: isHistoryLoading,
    isError: isHistoryError,
    error: historyError,
    refetch: refetchHistory,
  } = useTelemetryHistoryQuery(deviceId, historyParams);

  const { connectionState, reconnectCount, lastMessageAt } = useTelemetryStream(deviceId);
  const wsBadge = formatConnectionBadge(connectionState);

  // Build sensor metadata lookup from registered sensors + latest telemetry
  const sensorMetaMap = useMemo(() => {
    const map = new Map<string, { name: string; unit: string; dataType: string }>();
    (sensorsData?.items || []).forEach((s) => {
      map.set(s.code, {
        name: s.name || s.code,
        unit: s.unit || '',
        dataType: 'number',
      });
    });
    (latestData || []).forEach((pt) => {
      const existing = map.get(pt.sensor_code);
      map.set(pt.sensor_code, {
        name: pt.sensor_name || existing?.name || pt.sensor_code,
        unit: pt.unit ?? existing?.unit ?? '',
        dataType: pt.data_type || existing?.dataType || (typeof pt.value === 'number' ? 'number' : 'string'),
      });
    });
    (historyData?.items || []).forEach((pt) => {
      const existing = map.get(pt.sensor_code);
      if (!existing) {
        map.set(pt.sensor_code, {
          name: pt.sensor_name || pt.sensor_code,
          unit: pt.unit || '',
          dataType: pt.data_type || (typeof pt.value === 'number' ? 'number' : 'string'),
        });
      }
    });
    return map;
  }, [sensorsData, latestData, historyData]);

  const visibleLatestCards = latestData || [];

  const sensorDescriptors: SensorDescriptor[] = useMemo(() => {
    const codes = new Set<string>();
    (sensorsData?.items || []).forEach((s) => codes.add(s.code));
    (latestData || []).forEach((pt) => codes.add(pt.sensor_code));
    (historyData?.items || []).forEach((pt) => codes.add(pt.sensor_code));
    return Array.from(codes).map((code) => {
      const meta = sensorMetaMap.get(code);
      return {
        code,
        name: meta?.name || code,
        unit: meta?.unit || '',
      };
    });
  }, [sensorsData, latestData, historyData, sensorMetaMap]);

  const panelReadings: TelemetryReading[] = useMemo(
    () =>
      (historyData?.items || []).map((pt) => ({
        sensor_code: pt.sensor_code,
        value: pt.value,
        raw_value: pt.raw_value,
        timestamp: pt.timestamp,
        event_id: pt.event_id ?? undefined,
      })),
    [historyData]
  );

  const timeRangeLabel = useMemo(() => {
    if (useCustomRange) {
      if (customStart && customEnd) {
        return `${new Date(customStart).toLocaleString()} – ${new Date(customEnd).toLocaleString()}`;
      }
      if (customStart) return `From ${new Date(customStart).toLocaleString()}`;
      if (customEnd) return `Until ${new Date(customEnd).toLocaleString()}`;
      return 'Custom range (all history)';
    }
    const found = TIME_RANGES.find((r) => r.id === timeRange);
    return found ? `Last ${found.label}`.replace('Last All History', 'All History') : timeRange;
  }, [useCustomRange, customStart, customEnd, timeRange]);

  const computeExportDateFilters = () => {
    if (useCustomRange) {
      return {
        start_date: customStart ? new Date(customStart).toISOString() : undefined,
        end_date: customEnd ? new Date(customEnd).toISOString() : undefined,
        all_history: !customStart && !customEnd,
      };
    }
    if (timeRange === 'all') {
      return { all_history: true };
    }
    const now = new Date();
    const offsetMsMap: Record<string, number> = {
      '-15m': 15 * 60 * 1000,
      '-1h': 60 * 60 * 1000,
      '-6h': 6 * 60 * 60 * 1000,
      '-24h': 24 * 60 * 60 * 1000,
      '-7d': 7 * 24 * 60 * 60 * 1000,
      '-30d': 30 * 24 * 60 * 60 * 1000,
    };
    const offsetMs = offsetMsMap[timeRange] ?? 60 * 60 * 1000;
    return {
      start_date: new Date(now.getTime() - offsetMs).toISOString(),
      end_date: now.toISOString(),
      all_history: false,
    };
  };

  const handleServerExport = async (format: 'excel' | 'csv', sensorCodes?: string[]) => {
    setExportingFormat(format);
    try {
      const dateFilters = computeExportDateFilters();
      await reportsApi.exportReport({
        report_type: 'telemetry',
        format,
        filters: {
          device_id: deviceId,
          sensor_codes: sensorCodes && sensorCodes.length > 0 ? sensorCodes : undefined,
          ...dateFilters,
        },
      });
      enqueueSnackbar(`Telemetry ${format.toUpperCase()} export downloaded.`, { variant: 'success' });
    } catch (err: any) {
      if (format === 'csv' && historyData?.items && historyData.items.length > 0) {
        exportTelemetryToCSV(
          historyData.items,
          `${deviceCode || deviceId}_telemetry.csv`
        );
        enqueueSnackbar('Downloaded current telemetry window as CSV.', { variant: 'info' });
      } else {
        enqueueSnackbar(
          err?.response?.data?.detail || `Failed to export ${format.toUpperCase()} telemetry report.`,
          { variant: 'error' }
        );
      }
    } finally {
      setExportingFormat(null);
    }
  };

  const freshestTimestamp = useMemo(() => {
    const timestamps = [
      ...(latestData || []).map((p) => p.timestamp),
      ...(lastMessageAt ? [lastMessageAt] : []),
    ]
      .map((ts) => Date.parse(ts))
      .filter((n) => !Number.isNaN(n));
    if (timestamps.length === 0) return null;
    return new Date(Math.max(...timestamps)).toISOString();
  }, [latestData, lastMessageAt]);

  return (
    <div className="space-y-6">
      {/* Header & Connection Status Bar */}
      <div className="bg-white rounded-2xl border border-[#E4E7EC] p-5 shadow-xs space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-[#E4E7EC] pb-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5 text-[#101828] font-semibold text-sm">
              <Activity className="w-4 h-4 text-[#2563EB]" />
              <span>Live Streaming Telemetry Metrics</span>
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-mono border ${wsBadge.pillClass}`}
              >
                <span className={`w-2 h-2 rounded-full ${wsBadge.dotClass}`} />
                {wsBadge.online ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
                <span>{wsBadge.label}</span>
              </span>
              {reconnectCount > 0 && (
                <span className="text-[11px] font-mono text-slate-500">
                  Reconnects: {reconnectCount}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1">
                <Clock className="w-3.5 h-3.5 text-slate-400" />
                Freshness:{' '}
                <strong className="text-slate-700 font-medium">
                  {freshestTimestamp
                    ? `${dayjs(freshestTimestamp).fromNow()} (${new Date(freshestTimestamp).toLocaleTimeString()})`
                    : 'No readings yet'}
                </strong>
              </span>
              {historyData && (
                <span className="font-mono text-[11px] text-slate-400">
                  Points loaded: {historyData.total_points}
                </span>
              )}
            </div>
          </div>

          {/* Server CSV Export Action */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => handleServerExport('csv')}
              disabled={exportingFormat !== null}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-blue-50 hover:bg-blue-100 text-[#2563EB] border border-blue-200 rounded-xl text-xs font-semibold transition-all cursor-pointer disabled:opacity-50"
            >
              {exportingFormat === 'csv' ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Download className="w-3.5 h-3.5" />
              )}
              <span>Export Server CSV</span>
            </button>
          </div>
        </div>

        {/* Time Range & Sensor Filter Controls */}
        <div className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs font-semibold text-slate-500 mr-1">Time Range:</span>
              {TIME_RANGES.map((range) => {
                const active = !useCustomRange && timeRange === range.id;
                return (
                  <button
                    key={range.id}
                    type="button"
                    onClick={() => {
                      setUseCustomRange(false);
                      setTimeRange(range.id);
                    }}
                    className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                      active
                        ? 'bg-[#2563EB] text-white shadow-2xs'
                        : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                    }`}
                  >
                    {range.label}
                  </button>
                );
              })}
              <button
                type="button"
                onClick={() => setUseCustomRange((v) => !v)}
                className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                  useCustomRange
                    ? 'bg-[#2563EB] text-white shadow-2xs'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                Custom
              </button>
            </div>

            {useCustomRange && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <input
                  type="datetime-local"
                  value={customStart}
                  onChange={(e) => setCustomStart(e.target.value)}
                  className="px-2.5 py-1 bg-slate-50 border border-slate-300 rounded-lg text-slate-800"
                />
                <span className="text-slate-400">to</span>
                <input
                  type="datetime-local"
                  value={customEnd}
                  onChange={(e) => setCustomEnd(e.target.value)}
                  className="px-2.5 py-1 bg-slate-50 border border-slate-300 rounded-lg text-slate-800"
                />
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Latest KPI Cards */}
      <div className="bg-white rounded-2xl border border-[#E4E7EC] p-5 shadow-xs space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
            Latest Sensor Readings
          </h3>
        </div>

        {isLatestLoading ? (
          <div className="p-8 text-center text-xs text-slate-400 animate-pulse font-medium">
            Loading latest sensor values...
          </div>
        ) : isLatestError ? (
          <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{(latestError as Error)?.message || 'Failed to load latest telemetry.'}</span>
            </div>
            <button
              type="button"
              onClick={() => refetchLatest()}
              className="px-3 py-1 bg-white border border-rose-200 rounded-lg font-semibold cursor-pointer"
            >
              Retry
            </button>
          </div>
        ) : visibleLatestCards.length === 0 ? (
          <div className="p-8 text-center text-xs text-[#667085] font-medium bg-[#F8FAFC] rounded-xl border border-[#E4E7EC]">
            No live telemetry points received yet for the selected filters.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {visibleLatestCards.map((point: TelemetryLatest) => {
              const meta = sensorMetaMap.get(point.sensor_code);
              const unit = point.unit ?? meta?.unit ?? '';
              const sensorName = point.sensor_name || meta?.name || point.sensor_code;
              const formattedVal =
                typeof point.value === 'number'
                  ? Number(point.value).toFixed(2)
                  : String(point.value);
              return (
                <div
                  key={point.sensor_code}
                  className="bg-[#101828] neon-card rounded-xl p-5 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <span className="text-[11px] font-mono text-[#98A2B3] uppercase tracking-wider block truncate">
                        {point.sensor_code}
                      </span>
                      {sensorName !== point.sensor_code && (
                        <span className="text-[11px] text-slate-400 truncate block">
                          {sensorName}
                        </span>
                      )}
                    </div>
                    <span className="live-dot shrink-0" />
                  </div>
                  <div className="font-sensor-value neon-blue flex items-baseline gap-1.5">
                    <span>{formattedVal}</span>
                    {unit && <span className="text-sm font-mono text-[#98A2B3]">{unit}</span>}
                  </div>
                  <div className="text-[12px] font-mono text-[#98A2B3]">
                    Updated {dayjs(point.timestamp).fromNow()}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Advanced Telemetry Charts */}
      <div className="space-y-4">
        {isHistoryError && (
          <div className="bg-white rounded-2xl border border-rose-200 p-6 text-rose-700 text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{(historyError as Error)?.message || 'Failed to load telemetry history.'}</span>
            </div>
            <button
              type="button"
              onClick={() => refetchHistory()}
              className="px-3 py-1.5 bg-rose-50 border border-rose-200 rounded-lg font-semibold cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}

        <AdvancedTelemetryPanel
          key={deviceId}
          readings={panelReadings}
          sensors={sensorDescriptors}
          streamState={mapStreamState(connectionState)}
          timeRangeLabel={timeRangeLabel}
          historyIncomplete={
            isHistoryLoading || isHistoryError || (historyData?.items?.length ?? 0) >= 2000
          }
          onRefresh={() => {
            void refetchLatest();
            void refetchHistory();
          }}
          onExportExcel={(sensorCodes) => handleServerExport('excel', sensorCodes)}
        />
      </div>
    </div>
  );
};
