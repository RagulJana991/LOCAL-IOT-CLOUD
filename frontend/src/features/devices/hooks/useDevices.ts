import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useSnackbar } from 'notistack';
import {
  getDevices,
  getDeviceById,
  createDevice,
  updateDevice,
  deleteDevice,
  getDeviceCredentials,
  createDeviceCredential,
  rotateDeviceCredential,
  revokeDeviceCredential,
  getAllDevices,
  getProtocolAdapters,
  getDeviceProtocolConfig,
  getDeviceProtocolRuntime,
  verifyDeviceSouthbound,
  upsertDeviceProtocolConfig,
  validateDeviceProtocolConfig,
  getDeviceCapabilities,
  updateDeviceCapabilities,
  provisionVesDevice,
} from '../api/device';
import type {
  DeviceCapabilityItem,
  DeviceCreate,
  DeviceProtocolConfigUpsert,
  DeviceUpdate,
  DeviceFilter,
  VesProvisionPayload,
} from '../types';

export const deviceKeys = {
  all: ['devices'] as const,
  lists: () => [...deviceKeys.all, 'list'] as const,
  list: (gatewayId: string, page: number, pageSize: number, filters: DeviceFilter) =>
    [...deviceKeys.lists(), { gatewayId, page, pageSize, ...filters }] as const,
  details: () => [...deviceKeys.all, 'detail'] as const,
  detail: (id: string) => [...deviceKeys.details(), id] as const,
  credentials: (id: string) => [...deviceKeys.detail(id), 'credentials'] as const,
};

export const useDevicesQuery = (
  gatewayId: string,
  page: number,
  pageSize: number,
  filters: DeviceFilter = {}
) => {
  return useQuery({
    queryKey: deviceKeys.list(gatewayId, page, pageSize, filters),
    queryFn: () => getDevices(gatewayId, page, pageSize, filters),
    enabled: !!gatewayId,
    placeholderData: (previousData) => previousData,
  });
};

export const useDeviceDetailsQuery = (id: string) => {
  return useQuery({
    queryKey: deviceKeys.detail(id),
    queryFn: () => getDeviceById(id),
    enabled: !!id,
  });
};

export const useCreateDeviceMutation = (gatewayId: string) => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: DeviceCreate) => createDevice(gatewayId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: deviceKeys.lists() });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'live-status'] });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'overview'] });
    },
  });
};

export const useUpdateDeviceMutation = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: DeviceUpdate }) => updateDevice(id, data),
    onSuccess: (updatedDevice) => {
      queryClient.invalidateQueries({ queryKey: deviceKeys.lists() });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'live-status'] });
      queryClient.setQueryData(deviceKeys.detail(updatedDevice.id), updatedDevice);
    },
  });
};

export const useDeleteDeviceMutation = () => {
  const queryClient = useQueryClient();
  const { enqueueSnackbar } = useSnackbar();

  return useMutation({
    mutationFn: (id: string) => deleteDevice(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: deviceKeys.lists() });
      queryClient.invalidateQueries({ queryKey: ['devices', 'all'] });
      queryClient.invalidateQueries({ queryKey: ['sensors'] });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'live-status'] });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'overview'] });
      enqueueSnackbar('Device deleted successfully', { variant: 'success' });
    },
    onError: (error: any) => {
      enqueueSnackbar(
        error.response?.data?.message || error.response?.data?.detail || 'Failed to delete device',
        { variant: 'error' }
      );
    },
  });
};

export const useDeviceCredentialsQuery = (deviceId: string) => {
  return useQuery({
    queryKey: deviceKeys.credentials(deviceId),
    queryFn: () => getDeviceCredentials(deviceId),
    enabled: !!deviceId,
  });
};

export const useCreateDeviceCredentialMutation = (deviceId: string) => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (name?: string) => createDeviceCredential(deviceId, name),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: deviceKeys.credentials(deviceId) });
    },
  });
};

export const useRotateDeviceCredentialMutation = (deviceId: string) => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (credentialId: string) => rotateDeviceCredential(deviceId, credentialId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: deviceKeys.credentials(deviceId) });
    },
  });
};

export const useRevokeDeviceCredentialMutation = (deviceId: string) => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (credentialId: string) => revokeDeviceCredential(deviceId, credentialId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: deviceKeys.credentials(deviceId) });
    },
  });
};

export const useAllDevicesQuery = (search?: string) => {
  return useQuery({
    queryKey: ['devices', 'all', search],
    queryFn: () => getAllDevices(search),
  });
};

export const useProtocolAdaptersQuery = () => {
  return useQuery({
    queryKey: ['devices', 'protocol-adapters'],
    queryFn: getProtocolAdapters,
  });
};

export const useDeviceProtocolConfigQuery = (deviceId: string) => {
  return useQuery({
    queryKey: [...deviceKeys.detail(deviceId), 'protocol-config'],
    queryFn: () => getDeviceProtocolConfig(deviceId),
    enabled: !!deviceId,
  });
};

export const useDeviceProtocolRuntimeQuery = (deviceId: string) => {
  return useQuery({
    queryKey: [...deviceKeys.detail(deviceId), 'protocol-runtime'],
    queryFn: () => getDeviceProtocolRuntime(deviceId),
    enabled: !!deviceId,
    refetchInterval: 5000,
  });
};

export const useUpsertDeviceProtocolConfigMutation = (deviceId: string) => {
  const queryClient = useQueryClient();
  const { enqueueSnackbar } = useSnackbar();

  return useMutation({
    mutationFn: (data: DeviceProtocolConfigUpsert) => upsertDeviceProtocolConfig(deviceId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [...deviceKeys.detail(deviceId), 'protocol-config'] });
      queryClient.invalidateQueries({ queryKey: [...deviceKeys.detail(deviceId), 'protocol-runtime'] });
      queryClient.invalidateQueries({ queryKey: deviceKeys.detail(deviceId) });
      enqueueSnackbar('Protocol configuration saved and validated.', { variant: 'success' });
    },
    onError: (error: any) => {
      enqueueSnackbar(
        error.response?.data?.detail || 'Failed to save protocol configuration',
        { variant: 'error' }
      );
    },
  });
};

export const useValidateDeviceProtocolConfigMutation = (deviceId: string) => {
  const queryClient = useQueryClient();
  const { enqueueSnackbar } = useSnackbar();

  return useMutation({
    mutationFn: () => validateDeviceProtocolConfig(deviceId),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: [...deviceKeys.detail(deviceId), 'protocol-config'] });
      queryClient.invalidateQueries({ queryKey: [...deviceKeys.detail(deviceId), 'protocol-runtime'] });
      enqueueSnackbar(res.message, { variant: res.valid ? 'success' : 'warning' });
    },
  });
};

export const useVerifyDeviceSouthboundMutation = (deviceId: string) => {
  const queryClient = useQueryClient();
  const { enqueueSnackbar } = useSnackbar();

  return useMutation({
    mutationFn: () => verifyDeviceSouthbound(deviceId),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: [...deviceKeys.detail(deviceId), 'protocol-runtime'] });
      enqueueSnackbar(res.message || 'Southbound check finished.', {
        variant: res.connected ? 'success' : 'warning',
      });
    },
    onError: (error: any) => {
      enqueueSnackbar(error.response?.data?.detail || 'Southbound verification failed', { variant: 'error' });
    },
  });
};

export const useDeviceCapabilitiesQuery = (deviceId: string) => {
  return useQuery({
    queryKey: [...deviceKeys.detail(deviceId), 'capabilities'],
    queryFn: () => getDeviceCapabilities(deviceId),
    enabled: !!deviceId,
  });
};

export const useUpdateDeviceCapabilitiesMutation = (deviceId: string) => {
  const queryClient = useQueryClient();
  const { enqueueSnackbar } = useSnackbar();

  return useMutation({
    mutationFn: (capabilities: DeviceCapabilityItem[]) => updateDeviceCapabilities(deviceId, capabilities),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: [...deviceKeys.detail(deviceId), 'capabilities'] });
      enqueueSnackbar('Device capabilities updated.', { variant: 'success' });
    },
    onError: (error: any) => {
      enqueueSnackbar(error.response?.data?.detail || 'Failed to update capabilities', { variant: 'error' });
    },
  });
};

export const useProvisionVesDeviceMutation = (deviceId: string) => {
  const queryClient = useQueryClient();
  const { enqueueSnackbar } = useSnackbar();

  return useMutation({
    mutationFn: (payload?: VesProvisionPayload) => provisionVesDevice(deviceId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: deviceKeys.detail(deviceId) });
      queryClient.invalidateQueries({ queryKey: [...deviceKeys.detail(deviceId), 'protocol-config'] });
      queryClient.invalidateQueries({ queryKey: [...deviceKeys.detail(deviceId), 'capabilities'] });
      enqueueSnackbar('Virtual device provisioned for VES simulation.', { variant: 'success' });
    },
    onError: (error: any) => {
      enqueueSnackbar(error.response?.data?.detail || 'Failed to provision virtual device', { variant: 'error' });
    },
  });
};
