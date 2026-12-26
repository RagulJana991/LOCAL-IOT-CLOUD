import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { getLatestTelemetry, getTelemetryHistory } from '../api/telemetry';
import type { TelemetryHistory, TelemetryHistoryParams, TelemetryLatest, TelemetryPoint } from '../types';
import { wsManager, type WsConnectionState } from '../../../services/websocket/websocket';

export const telemetryKeys = {
  all: ['telemetry'] as const,
  latest: (deviceId: string) => [...telemetryKeys.all, 'latest', deviceId] as const,
  history: (deviceId: string, params: TelemetryHistoryParams) =>
    [...telemetryKeys.all, 'history', deviceId, params] as const,
};

const MAX_LIVE_HISTORY_POINTS = 2000;

function parseEpochMs(ts: string | undefined | null): number {
  if (!ts) return 0;
  const parsed = Date.parse(ts);
  return Number.isNaN(parsed) ? 0 : parsed;
}

function isSamePoint(a: TelemetryPoint, b: TelemetryPoint): boolean {
  if (a.event_id && b.event_id && a.event_id === b.event_id) {
    return true;
  }
  return a.sensor_code === b.sensor_code && parseEpochMs(a.timestamp) === parseEpochMs(b.timestamp);
}

export function mergeTelemetryPoint(items: TelemetryPoint[], incoming: TelemetryPoint): TelemetryPoint[] {
  const existingIdx = items.findIndex((item) => isSamePoint(item, incoming));
  if (existingIdx >= 0) {
    const next = [...items];
    next[existingIdx] = { ...items[existingIdx], ...incoming };
    return next;
  }

  const incomingMs = parseEpochMs(incoming.timestamp);
  const next = [...items, incoming];
  if (next.length >= 2 && parseEpochMs(next[next.length - 2].timestamp) > incomingMs) {
    next.sort((a, b) => parseEpochMs(a.timestamp) - parseEpochMs(b.timestamp));
  }
  return next.slice(-MAX_LIVE_HISTORY_POINTS);
}

export const useLatestTelemetryQuery = (deviceId: string) => {
  return useQuery({
    queryKey: telemetryKeys.latest(deviceId),
    queryFn: () => getLatestTelemetry(deviceId),
    enabled: !!deviceId,
    refetchOnWindowFocus: false,
  });
};

export const useTelemetryHistoryQuery = (deviceId: string, params: TelemetryHistoryParams) => {
  return useQuery({
    queryKey: telemetryKeys.history(deviceId, params),
    queryFn: () => getTelemetryHistory(deviceId, params),
    enabled: !!deviceId,
    refetchOnWindowFocus: false,
  });
};

/**
 * Subscribes to live device telemetry over WebSocket, deduplicates and orders
 * out-of-order frames, exposes real connection state, and backfills history on reconnect.
 */
export const useTelemetryStream = (deviceId: string) => {
  const queryClient = useQueryClient();
  const [connectionState, setConnectionState] = useState<WsConnectionState>('connecting');
  const [reconnectCount, setReconnectCount] = useState(0);
  const [lastMessageAt, setLastMessageAt] = useState<string | null>(null);
  const lastReconnectSeenRef = useRef(0);

  useEffect(() => {
    if (!deviceId) {
      setConnectionState('disconnected');
      return;
    }

    const topic = `telemetry:stream:${deviceId}`;

    const handleIncomingTelemetry = (rawPoint: any) => {
      const point: TelemetryPoint = {
        sensor_code: rawPoint.sensor_code,
        sensor_name: rawPoint.sensor_name ?? null,
        sensor_type: rawPoint.sensor_type || 'sensor',
        unit: rawPoint.unit ?? null,
        data_type: rawPoint.data_type ?? null,
        value: rawPoint.value,
        raw_value: rawPoint.raw_value ?? rawPoint.value,
        timestamp: rawPoint.timestamp || new Date().toISOString(),
        event_id: rawPoint.event_id ?? null,
      };

      setLastMessageAt(point.timestamp);

      // 1. Update latest telemetry cache only if incoming reading is not older than existing
      queryClient.setQueryData<TelemetryLatest[]>(
        telemetryKeys.latest(deviceId),
        (oldData) => {
          const latestPoint: TelemetryLatest = {
            ...point,
            data_type:
              point.data_type ||
              (typeof point.value === 'number' ? 'number' : typeof point.value === 'boolean' ? 'boolean' : 'string'),
          };
          if (!oldData) return [latestPoint];

          const existingIndex = oldData.findIndex((p) => p.sensor_code === point.sensor_code);
          if (existingIndex === -1) {
            return [...oldData, latestPoint];
          }
          const existing = oldData[existingIndex];
          if (parseEpochMs(point.timestamp) < parseEpochMs(existing.timestamp)) {
            return oldData;
          }
          const updated = [...oldData];
          updated[existingIndex] = { ...existing, ...latestPoint };
          return updated;
        }
      );

      // 2. Merge chronologically with deduplication into active history queries for this device
      const historyQueries = queryClient
        .getQueryCache()
        .findAll({ queryKey: ['telemetry', 'history', deviceId] });

      for (const query of historyQueries) {
        const params: TelemetryHistoryParams = ((query.queryKey as any)[3] || {}) as TelemetryHistoryParams;
        // Do not append live streaming events into a bounded historical window that ends in the past
        if (params.end_time && params.end_time !== 'now()') {
          continue;
        }
        if (
          params.sensor_codes &&
          params.sensor_codes.length > 0 &&
          !params.sensor_codes.includes(point.sensor_code)
        ) {
          continue;
        }

        queryClient.setQueryData<TelemetryHistory>(query.queryKey, (oldData) => {
          if (!oldData || !Array.isArray(oldData.items)) {
            return oldData;
          }
          const updatedItems = mergeTelemetryPoint(oldData.items, point);
          const sensorCodes = oldData.sensor_codes?.includes(point.sensor_code)
            ? oldData.sensor_codes
            : [...(oldData.sensor_codes || []), point.sensor_code];

          return {
            ...oldData,
            sensor_codes: sensorCodes,
            total_points: updatedItems.length,
            items: updatedItems,
          };
        });
      }
    };

    const unsubscribeData = wsManager.subscribeTelemetry(deviceId, handleIncomingTelemetry);
    const unsubscribeState = wsManager.subscribeConnectionState(topic, (state, meta) => {
      setConnectionState(state);
      setReconnectCount(meta.reconnectCount);
      if (state === 'connected' && meta.reconnectCount > lastReconnectSeenRef.current) {
        lastReconnectSeenRef.current = meta.reconnectCount;
        // Backfill any missed points while disconnected
        queryClient.invalidateQueries({ queryKey: telemetryKeys.latest(deviceId) });
        queryClient.invalidateQueries({
          predicate: (q) =>
            Array.isArray(q.queryKey) &&
            q.queryKey[0] === 'telemetry' &&
            q.queryKey[1] === 'history' &&
            q.queryKey[2] === deviceId,
        });
      }
    });

    return () => {
      unsubscribeState();
      unsubscribeData();
    };
  }, [deviceId, queryClient]);

  return {
    isConnected: connectionState === 'connected',
    connectionState,
    reconnectCount,
    lastMessageAt,
  };
};
