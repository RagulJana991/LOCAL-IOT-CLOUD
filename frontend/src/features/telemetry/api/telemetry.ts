import api from '../../../services/api/axios';
import type { TelemetryLatest, TelemetryHistory, TelemetryHistoryParams } from '../types';

export const getLatestTelemetry = async (deviceId: string): Promise<TelemetryLatest[]> => {
  const response = await api.get<TelemetryLatest[]>(`/devices/${deviceId}/telemetry/latest`);
  return response.data;
};

export const getTelemetryHistory = async (
  deviceId: string,
  params: TelemetryHistoryParams = {}
): Promise<TelemetryHistory> => {
  const searchParams = new URLSearchParams();
  if (params.start_time) searchParams.set('start_time', params.start_time);
  if (params.end_time) searchParams.set('end_time', params.end_time);
  if (params.aggregation) searchParams.set('aggregation', params.aggregation);
  if (params.window) searchParams.set('window', params.window);
  if (params.sensor_codes && params.sensor_codes.length > 0) {
    params.sensor_codes.forEach((code) => searchParams.append('sensor_codes', code));
  }

  const response = await api.get<TelemetryHistory>(`/devices/${deviceId}/telemetry/history`, {
    params: searchParams,
  });
  return response.data;
};
