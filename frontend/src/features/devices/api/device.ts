import api from '../../../services/api/axios';
import type {
  Device,
  DeviceCapabilitiesResponse,
  DeviceCapabilityItem,
  DeviceCreate,
  DeviceUpdate,
  DeviceFilter,
  DeviceListResponse,
  DeviceProtocolConfig,
  DeviceProtocolConfigUpsert,
  DeviceProtocolRuntime,
  ProtocolAdapterStatus,
  ProtocolValidationResult,
  VesProvisionPayload,
  VesProvisionResult,
} from '../types';

export const getDevices = async (
  gatewayId: string,
  page = 1,
  pageSize = 10,
  filters: DeviceFilter = {}
): Promise<DeviceListResponse> => {
  const response = await api.get<DeviceListResponse>(
    `/gateways/${gatewayId}/devices/`,
    {
      params: {
        page,
        page_size: pageSize,
        search: filters.search || undefined,
        status: filters.status || undefined,
        device_type: filters.device_type || undefined,
        device_category: filters.device_category || undefined,
        management_method: filters.management_method || undefined,
        connectivity_protocol: filters.connectivity_protocol || undefined,
      },
    }
  );
  return response.data;
};

export const getDeviceById = async (deviceId: string): Promise<Device> => {
  const response = await api.get<Device>(`/devices/${deviceId}`);
  return response.data;
};

export const createDevice = async (
  gatewayId: string,
  data: DeviceCreate
): Promise<Device> => {
  const response = await api.post<Device>(
    `/gateways/${gatewayId}/devices/`,
    data
  );
  return response.data;
};

export const updateDevice = async (
  deviceId: string,
  data: DeviceUpdate
): Promise<Device> => {
  const response = await api.patch<Device>(`/devices/${deviceId}`, data);
  return response.data;
};

export const deleteDevice = async (deviceId: string): Promise<void> => {
  await api.delete(`/devices/${deviceId}`);
};

export const getDeviceCredentials = async (deviceId: string) => {
  const response = await api.get(`/devices/${deviceId}/credentials`);
  return response.data;
};

export const createDeviceCredential = async (deviceId: string, name = 'Primary Key') => {
  const response = await api.post(`/devices/${deviceId}/credentials`, { name });
  return response.data;
};

export const rotateDeviceCredential = async (deviceId: string, credentialId: string) => {
  const response = await api.post(`/devices/${deviceId}/credentials/${credentialId}/rotate`);
  return response.data;
};

export const revokeDeviceCredential = async (deviceId: string, credentialId: string) => {
  await api.delete(`/devices/${deviceId}/credentials/${credentialId}`);
};

export const getAllDevices = async (search?: string): Promise<Device[]> => {
  const response = await api.get<Device[]>('/devices/', {
    params: { search: search || undefined },
  });
  return response.data;
};

export const getProtocolAdapters = async (): Promise<ProtocolAdapterStatus[]> => {
  const response = await api.get<ProtocolAdapterStatus[]>('/devices/protocol-adapters');
  return response.data;
};

export const getDeviceProtocolConfig = async (deviceId: string): Promise<DeviceProtocolConfig> => {
  const response = await api.get<DeviceProtocolConfig>(`/devices/${deviceId}/protocol-config`);
  return response.data;
};

export const upsertDeviceProtocolConfig = async (
  deviceId: string,
  data: DeviceProtocolConfigUpsert
): Promise<DeviceProtocolConfig> => {
  const response = await api.put<DeviceProtocolConfig>(`/devices/${deviceId}/protocol-config`, data);
  return response.data;
};

export const validateDeviceProtocolConfig = async (
  deviceId: string
): Promise<ProtocolValidationResult> => {
  const response = await api.post<ProtocolValidationResult>(
    `/devices/${deviceId}/protocol-config/validate`
  );
  return response.data;
};

export const getDeviceProtocolRuntime = async (
  deviceId: string
): Promise<DeviceProtocolRuntime> => {
  const response = await api.get<DeviceProtocolRuntime>(
    `/devices/${deviceId}/protocol-runtime`
  );
  return response.data;
};

export const verifyDeviceSouthbound = async (deviceId: string): Promise<Record<string, any>> => {
  const response = await api.post<Record<string, any>>(`/devices/${deviceId}/verify-southbound`);
  return response.data;
};

export const getDeviceCapabilities = async (
  deviceId: string
): Promise<DeviceCapabilitiesResponse> => {
  const response = await api.get<DeviceCapabilitiesResponse>(`/devices/${deviceId}/capabilities`);
  return response.data;
};

export const updateDeviceCapabilities = async (
  deviceId: string,
  capabilities: DeviceCapabilityItem[]
): Promise<DeviceCapabilitiesResponse> => {
  const response = await api.put<DeviceCapabilitiesResponse>(`/devices/${deviceId}/capabilities`, {
    capabilities,
  });
  return response.data;
};

export const provisionVesDevice = async (
  deviceId: string,
  payload?: VesProvisionPayload
): Promise<VesProvisionResult> => {
  const response = await api.post<VesProvisionResult>(`/devices/${deviceId}/provision/ves`, payload || {});
  return response.data;
};
