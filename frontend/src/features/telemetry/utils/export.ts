import type { TelemetryPoint } from '../types';

const FORMULA_PREFIXES = ['=', '+', '-', '@', '\t', '\r'];

function sanitizeCsvCell(val: unknown): string {
  if (val === null || val === undefined) return '';
  if (typeof val === 'number' || typeof val === 'boolean') return String(val);
  let str = String(val);
  if (str.length > 0 && FORMULA_PREFIXES.includes(str[0])) {
    str = `'${str}`;
  }
  const escaped = str.replace(/"/g, '""');
  return `"${escaped}"`;
}

/**
 * Converts an array of TelemetryPoints into a formula-safe CSV blob and triggers a browser download.
 */
export const exportTelemetryToCSV = (
  data: (TelemetryPoint | any)[],
  filename = 'telemetry_export.csv',
  fallbackSensorCode?: string,
  fallbackSensorType?: string
) => {
  if (!data || data.length === 0) return;

  const headers = [
    'Timestamp',
    'Sensor Code',
    'Sensor Name',
    'Sensor Type',
    'Unit',
    'Raw Value',
    'Calibrated Value',
  ];

  const csvRows = [headers.join(',')];

  data.forEach((point) => {
    const rawCode = point.sensor_code ?? point.sensorCode ?? point.sensor ?? point.code ?? fallbackSensorCode;
    const rawName = point.sensor_name ?? point.sensorName ?? '';
    const rawType = point.sensor_type ?? point.sensorType ?? point.type ?? fallbackSensorType;
    const unit = point.unit ?? '';

    const sensorCode =
      rawCode !== undefined && rawCode !== null && String(rawCode) !== 'undefined' && String(rawCode) !== 'null'
        ? String(rawCode)
        : fallbackSensorCode || 'UNKNOWN';

    const sensorType =
      rawType !== undefined && rawType !== null && String(rawType) !== 'undefined' && String(rawType) !== 'null'
        ? String(rawType)
        : fallbackSensorType || 'sensor';

    const value = point.value !== undefined && point.value !== null ? point.value : '';
    const rawValue = point.raw_value !== undefined && point.raw_value !== null ? point.raw_value : value;

    let timestampStr = '';
    if (point.timestamp) {
      try {
        timestampStr = new Date(point.timestamp).toISOString();
      } catch {
        timestampStr = String(point.timestamp);
      }
    } else {
      timestampStr = new Date().toISOString();
    }

    const row = [
      sanitizeCsvCell(timestampStr),
      sanitizeCsvCell(sensorCode),
      sanitizeCsvCell(rawName),
      sanitizeCsvCell(sensorType),
      sanitizeCsvCell(unit),
      sanitizeCsvCell(rawValue),
      sanitizeCsvCell(value),
    ];
    csvRows.push(row.join(','));
  });

  const csvString = csvRows.join('\n');
  const blob = new Blob([csvString], { type: 'text/csv;charset=utf-8;' });

  const link = document.createElement('a');
  if (link.download !== undefined) {
    const url = URL.createObjectURL(blob);
    link.setAttribute('href', url);
    link.setAttribute('download', filename);
    link.style.visibility = 'hidden';
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  }
};
