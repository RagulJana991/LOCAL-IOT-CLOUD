import apiClient from '@/services/api/axios';

export interface PlatformCapabilities {
  cloud: {
    connected: boolean;
  };
  ai: {
    licensed: boolean;
    configured: boolean;
    provider: string;
  };
  email_notifications: {
    configured: boolean;
    provider: string;
  };
  mqtt: {
    configured: boolean;
    host: string;
    tls: boolean;
    online: boolean;
  };
  reports: {
    licensed: boolean;
    available: boolean;
  };
  analytics: {
    licensed: boolean;
    available: boolean;
  };
  environment: {
    app_env: string;
    allow_demo_data: boolean;
    allow_simulators: boolean;
  };
}

export const getPlatformCapabilities = async (): Promise<PlatformCapabilities> => {
  const response = await apiClient.get<PlatformCapabilities>('/platform/capabilities');
  return response.data;
};
