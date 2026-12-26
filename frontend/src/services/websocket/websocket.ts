import api from '../api/axios';
import { getWebSocketBaseUrl } from '../../config/api';
import { ReconnectionManager } from './reconnect';
import { SubscriptionManager } from './subscriptions';

const WS_BASE_URL = getWebSocketBaseUrl();

export type WsConnectionState =
  | 'connecting'
  | 'connected'
  | 'reconnecting'
  | 'disconnected'
  | 'error';

export type WsStateListener = (state: WsConnectionState, meta: { reconnectCount: number }) => void;

class WebSocketManager {
  private sockets: Map<string, WebSocket> = new Map();
  private reconnectManagers: Map<string, ReconnectionManager> = new Map();
  private connectionStates: Map<string, WsConnectionState> = new Map();
  private reconnectCounts: Map<string, number> = new Map();
  private stateListeners: Map<string, Set<WsStateListener>> = new Map();
  public subscriptions: SubscriptionManager = new SubscriptionManager();

  private setTopicState(topic: string, state: WsConnectionState) {
    this.connectionStates.set(topic, state);
    const reconnectCount = this.reconnectCounts.get(topic) ?? 0;
    const listeners = this.stateListeners.get(topic);
    if (listeners) {
      listeners.forEach((cb) => cb(state, { reconnectCount }));
    }
  }

  public getConnectionState(topic: string): WsConnectionState {
    return this.connectionStates.get(topic) ?? 'disconnected';
  }

  public subscribeConnectionState(topic: string, listener: WsStateListener): () => void {
    if (!this.stateListeners.has(topic)) {
      this.stateListeners.set(topic, new Set());
    }
    this.stateListeners.get(topic)!.add(listener);
    listener(this.getConnectionState(topic), {
      reconnectCount: this.reconnectCounts.get(topic) ?? 0,
    });

    return () => {
      const set = this.stateListeners.get(topic);
      if (!set) return;
      set.delete(listener);
      if (set.size === 0) {
        this.stateListeners.delete(topic);
      }
    };
  }

  /**
   * Connects to a specific telemetry stream endpoint with a fresh WebSocket ticket.
   */
  public connectTelemetry(deviceId: string) {
    const topic = `telemetry:stream:${deviceId}`;
    const getUrl = async () => {
      try {
        const res = await api.post('/telemetry/ws-ticket', { sensor_id: deviceId });
        const ticket = res.data.ticket;
        return `${WS_BASE_URL}/devices/${deviceId}/telemetry/stream?ticket=${encodeURIComponent(ticket)}`;
      } catch (err) {
        console.error(`[WS] Failed to obtain WS ticket for telemetry stream ${deviceId}`, err);
        return `${WS_BASE_URL}/devices/${deviceId}/telemetry/stream`;
      }
    };
    this._ensureConnection(topic, getUrl);
  }

  /**
   * Connects to a specific alerts stream endpoint.
   */
  public connectAlerts(projectId: string) {
    const topic = `alerts:stream:${projectId}`;
    const getUrl = async () => `${WS_BASE_URL}/projects/${projectId}/alerts/stream`;
    this._ensureConnection(topic, getUrl);
  }

  private _ensureConnection(topic: string, getUrl: () => Promise<string>) {
    if (this.sockets.has(topic)) {
      return;
    }

    if (!this.reconnectManagers.has(topic)) {
      this.reconnectManagers.set(topic, new ReconnectionManager());
    }

    this._connectInternal(topic, getUrl, false);
  }

  private async _connectInternal(topic: string, getUrl: () => Promise<string>, isReconnect: boolean) {
    this.setTopicState(topic, isReconnect ? 'reconnecting' : 'connecting');
    try {
      const url = await getUrl();
      if (!this.subscriptions.hasTopic(topic)) {
        this.setTopicState(topic, 'disconnected');
        return;
      }

      const ws = new WebSocket(url);
      this.sockets.set(topic, ws);

      ws.onopen = () => {
        const rm = this.reconnectManagers.get(topic);
        if (rm) rm.reset();
        if (isReconnect) {
          this.reconnectCounts.set(topic, (this.reconnectCounts.get(topic) ?? 0) + 1);
        }
        this.setTopicState(topic, 'connected');
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          this.subscriptions.publish(topic, data);
        } catch (e) {
          console.error(`[WS] Failed to parse message on ${topic}`, event.data);
        }
      };

      ws.onclose = () => {
        this.sockets.delete(topic);
        if (this.subscriptions.hasTopic(topic)) {
          this.setTopicState(topic, 'reconnecting');
          const rm = this.reconnectManagers.get(topic);
          if (rm) {
            rm.schedule(() => this._connectInternal(topic, getUrl, true));
          }
        } else {
          this.setTopicState(topic, 'disconnected');
        }
      };

      ws.onerror = () => {
        this.setTopicState(topic, 'error');
      };
    } catch {
      this.setTopicState(topic, 'error');
      if (this.subscriptions.hasTopic(topic)) {
        const rm = this.reconnectManagers.get(topic);
        if (rm) {
          rm.schedule(() => this._connectInternal(topic, getUrl, true));
        }
      }
    }
  }

  /**
   * Disconnects a specific topic entirely, preventing reconnects.
   */
  public disconnectTopic(topic: string) {
    if (this.sockets.has(topic)) {
      const ws = this.sockets.get(topic)!;
      ws.close();
      this.sockets.delete(topic);
    }

    if (this.reconnectManagers.has(topic)) {
      this.reconnectManagers.get(topic)!.reset();
      this.reconnectManagers.delete(topic);
    }

    this.setTopicState(topic, 'disconnected');
  }

  public disconnectTelemetry(deviceId: string) {
    this.disconnectTopic(`telemetry:stream:${deviceId}`);
  }

  public disconnectAlerts(projectId: string) {
    this.disconnectTopic(`alerts:stream:${projectId}`);
  }

  /**
   * Helper to subscribe to a device's telemetry stream.
   * Auto-connects if not already connected.
   */
  public subscribeTelemetry(deviceId: string, callback: (data: any) => void) {
    const topic = `telemetry:stream:${deviceId}`;
    this.subscriptions.subscribe(topic, callback);
    this.connectTelemetry(deviceId);

    return () => {
      this.subscriptions.unsubscribe(topic, callback);
      if (!this.subscriptions.hasTopic(topic)) {
        this.disconnectTelemetry(deviceId);
      }
    };
  }

  /**
   * Helper to subscribe to a project's alerts stream.
   * Auto-connects if not already connected.
   */
  public subscribeAlerts(projectId: string, callback: (data: any) => void) {
    const topic = `alerts:stream:${projectId}`;
    this.subscriptions.subscribe(topic, callback);
    this.connectAlerts(projectId);

    return () => {
      this.subscriptions.unsubscribe(topic, callback);
      if (!this.subscriptions.hasTopic(topic)) {
        this.disconnectAlerts(projectId);
      }
    };
  }
}

export const wsManager = new WebSocketManager();
