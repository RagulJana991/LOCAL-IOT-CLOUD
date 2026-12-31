import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  applyDeviceTemplate,
  applyDeviceTemplateRollback,
  applyDeviceTemplateUpgrade,
  assignDeviceTemplate,
  createDeviceFromTemplate,
  getDeviceTemplateAssignment,
  getDeviceTemplateConfiguration,
  getDeviceTemplateHistory,
  getDeviceTemplateUpdates,
  listDeviceTemplateSnapshots,
  previewDeviceFromTemplate,
  previewDeviceTemplate,
  previewDeviceTemplateRollback,
  previewDeviceTemplateUpgrade,
  previewExistingDeviceInheritance,
} from '../api/deviceTemplateApi';
import type {
  DeviceFromTemplateCreatePayload,
  DeviceFromTemplatePreviewPayload,
  ExistingDeviceTemplateApplyPayload,
  SnapshotType,
  TemplateAssignmentCreatePayload,
  TemplatePreviewRequestPayload,
  TemplateRollbackApplyPayload,
  TemplateRollbackPreviewPayload,
  TemplateUpgradeApplyPayload,
  TemplateUpgradePreviewPayload,
} from '../types';
import { shouldRetryTemplateQuery } from './useDeviceTemplates';

export const templateAssignmentKeys = {
  all: ['template-assignments'] as const,
  active: (deviceId: string) => [...templateAssignmentKeys.all, 'active', deviceId] as const,
  config: (deviceId: string) => [...templateAssignmentKeys.all, 'config', deviceId] as const,
  history: (deviceId: string, page: number, pageSize: number) =>
    [...templateAssignmentKeys.all, 'history', deviceId, page, pageSize] as const,
  updates: (deviceId: string) => [...templateAssignmentKeys.all, 'updates', deviceId] as const,
  snapshots: (deviceId: string, page: number, pageSize: number, snapshotType?: SnapshotType) =>
    [...templateAssignmentKeys.all, 'snapshots', deviceId, page, pageSize, snapshotType ?? 'ALL'] as const,
};

export const useDeviceTemplateAssignmentQuery = (deviceId: string, enabled = true) => {
  return useQuery({
    queryKey: templateAssignmentKeys.active(deviceId),
    queryFn: () => getDeviceTemplateAssignment(deviceId),
    enabled: enabled && Boolean(deviceId),
    retry: shouldRetryTemplateQuery,
  });
};

export const useDeviceTemplateConfigurationQuery = (deviceId: string, enabled = true) => {
  return useQuery({
    queryKey: templateAssignmentKeys.config(deviceId),
    queryFn: () => getDeviceTemplateConfiguration(deviceId),
    enabled: enabled && Boolean(deviceId),
    retry: shouldRetryTemplateQuery,
  });
};

export const useDeviceTemplateHistoryQuery = (
  deviceId: string,
  page = 1,
  pageSize = 20,
  enabled = true
) => {
  return useQuery({
    queryKey: templateAssignmentKeys.history(deviceId, page, pageSize),
    queryFn: () => getDeviceTemplateHistory(deviceId, page, pageSize),
    enabled: enabled && Boolean(deviceId),
    retry: shouldRetryTemplateQuery,
  });
};

export const usePreviewDeviceTemplateMutation = () => {
  return useMutation({
    mutationFn: ({
      deviceId,
      payload,
    }: {
      deviceId: string;
      payload: TemplatePreviewRequestPayload;
    }) => previewDeviceTemplate(deviceId, payload),
  });
};

export const usePreviewExistingDeviceInheritanceMutation = () => {
  return useMutation({
    mutationFn: ({
      deviceId,
      template_version_id,
      deployment,
    }: {
      deviceId: string;
      template_version_id: string;
      deployment?: Record<string, unknown>;
    }) => previewExistingDeviceInheritance(deviceId, { template_version_id, deployment }),
  });
};

export const usePreviewDeviceFromTemplateMutation = () => {
  return useMutation({
    mutationFn: (payload: DeviceFromTemplatePreviewPayload) => previewDeviceFromTemplate(payload),
  });
};

export const useCreateDeviceFromTemplateMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      payload,
      idempotencyKey,
    }: {
      payload: DeviceFromTemplateCreatePayload;
      idempotencyKey?: string;
    }) => createDeviceFromTemplate(payload, idempotencyKey),
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ['devices'] });
      queryClient.invalidateQueries({ queryKey: ['sensors'] });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'live-status'] });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'overview'] });
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.config(res.device_id) });
    },
  });
};

export const useApplyDeviceTemplateMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      deviceId,
      payload,
    }: {
      deviceId: string;
      payload: ExistingDeviceTemplateApplyPayload;
    }) => applyDeviceTemplate(deviceId, payload),
    onSuccess: (_res, { deviceId }) => {
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.active(deviceId) });
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.config(deviceId) });
      queryClient.invalidateQueries({
        queryKey: [...templateAssignmentKeys.all, 'history', deviceId],
      });
      queryClient.invalidateQueries({ queryKey: ['devices', 'detail', deviceId] });
      queryClient.invalidateQueries({ queryKey: ['sensors'] });
      queryClient.invalidateQueries({ queryKey: ['device-templates'] });
    },
  });
};

export const useAssignDeviceTemplateMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      deviceId,
      payload,
    }: {
      deviceId: string;
      payload: TemplateAssignmentCreatePayload;
    }) => assignDeviceTemplate(deviceId, payload),
    onSuccess: (_res, { deviceId }) => {
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.active(deviceId) });
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.config(deviceId) });
      queryClient.invalidateQueries({
        queryKey: [...templateAssignmentKeys.all, 'history', deviceId],
      });
    },
  });
};

// ---------------------------------------------------------------------------
// Phase 5A.3.2-F — Version Upgrades, Snapshots & Controlled Rollback Hooks
// ---------------------------------------------------------------------------

export const useDeviceTemplateUpdatesQuery = (deviceId: string, enabled = true) => {
  return useQuery({
    queryKey: templateAssignmentKeys.updates(deviceId),
    queryFn: () => getDeviceTemplateUpdates(deviceId),
    enabled: enabled && Boolean(deviceId),
    retry: shouldRetryTemplateQuery,
  });
};

export const useDeviceTemplateSnapshotsQuery = (
  deviceId: string,
  page = 1,
  pageSize = 20,
  enabled = true,
  snapshotType?: SnapshotType
) => {
  return useQuery({
    queryKey: templateAssignmentKeys.snapshots(deviceId, page, pageSize, snapshotType),
    queryFn: () => listDeviceTemplateSnapshots(deviceId, page, pageSize, snapshotType),
    enabled: enabled && Boolean(deviceId),
    retry: shouldRetryTemplateQuery,
  });
};

export const usePreviewTemplateUpgradeMutation = () => {
  return useMutation({
    mutationFn: ({
      deviceId,
      payload,
    }: {
      deviceId: string;
      payload: TemplateUpgradePreviewPayload;
    }) => previewDeviceTemplateUpgrade(deviceId, payload),
  });
};

export const useApplyTemplateUpgradeMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      deviceId,
      payload,
    }: {
      deviceId: string;
      payload: TemplateUpgradeApplyPayload;
    }) => applyDeviceTemplateUpgrade(deviceId, payload),
    onSuccess: (_res, { deviceId }) => {
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.active(deviceId) });
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.config(deviceId) });
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.updates(deviceId) });
      queryClient.invalidateQueries({
        queryKey: [...templateAssignmentKeys.all, 'history', deviceId],
      });
      queryClient.invalidateQueries({
        queryKey: [...templateAssignmentKeys.all, 'snapshots', deviceId],
      });
      queryClient.invalidateQueries({ queryKey: ['devices', 'detail', deviceId] });
      queryClient.invalidateQueries({ queryKey: ['sensors'] });
      queryClient.invalidateQueries({ queryKey: ['device-templates'] });
    },
  });
};

export const usePreviewTemplateRollbackMutation = () => {
  return useMutation({
    mutationFn: ({
      deviceId,
      payload,
    }: {
      deviceId: string;
      payload?: TemplateRollbackPreviewPayload;
    }) => previewDeviceTemplateRollback(deviceId, payload ?? {}),
  });
};

export const useApplyTemplateRollbackMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      deviceId,
      payload,
    }: {
      deviceId: string;
      payload: TemplateRollbackApplyPayload;
    }) => applyDeviceTemplateRollback(deviceId, payload),
    onSuccess: (_res, { deviceId }) => {
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.active(deviceId) });
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.config(deviceId) });
      queryClient.invalidateQueries({ queryKey: templateAssignmentKeys.updates(deviceId) });
      queryClient.invalidateQueries({
        queryKey: [...templateAssignmentKeys.all, 'history', deviceId],
      });
      queryClient.invalidateQueries({
        queryKey: [...templateAssignmentKeys.all, 'snapshots', deviceId],
      });
      queryClient.invalidateQueries({ queryKey: ['devices', 'detail', deviceId] });
      queryClient.invalidateQueries({ queryKey: ['sensors'] });
      queryClient.invalidateQueries({ queryKey: ['device-templates'] });
    },
  });
};
