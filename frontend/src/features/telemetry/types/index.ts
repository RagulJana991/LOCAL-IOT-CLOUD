export interface TelemetryPoint {
  sensor_code: string;
  sensor_name?: string | null;
  sensor_type: string;
  unit?: string | null;
  data_type?: string | null;
  value: number | boolean | string;
  raw_value: number | boolean | string;
  timestamp: string;
  event_id?: string | null;
}

export interface TelemetryLatest extends TelemetryPoint {
  data_type: string;
}

export interface TelemetryHistory {
  device_id: string;
  sensor_codes: string[];
  total_points: number;
  items: TelemetryPoint[];
}

export interface TelemetryHistoryParams {
  start_time?: string;
  end_time?: string;
  sensor_codes?: string[];
  aggregation?: string;
  window?: string;
}
