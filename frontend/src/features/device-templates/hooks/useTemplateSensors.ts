import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  addTemplateSensor,
  deleteTemplateSensor,
  listTemplateSensors,
  updateTemplateSensor,
} from '../api/deviceTemplateApi';
import type { TemplateSensorCreatePayload, TemplateSensorUpdatePayload } from '../types';
import { deviceTemplateKeys, shouldRetryTemplateQuery } from './useDeviceTemplates';
import { templateVersionKeys } from './useTemplateVersions';

export const templateSensorKeys = {
  all: ['template-sensors'] as const,
  list: (versionId: string) => [...templateSensorKeys.all, 'list', versionId] as const,
};

export const useTemplateSensorsQuery = (versionId: string, enabled = true) => {
  return useQuery({
    queryKey: templateSensorKeys.list(versionId),
    queryFn: () => listTemplateSensors(versionId),
    enabled: enabled && Boolean(versionId),
    retry: shouldRetryTemplateQuery,
  });
};

export const useAddTemplateSensorMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      versionId,
      payload,
    }: {
      versionId: string;
      payload: TemplateSensorCreatePayload;
    }) => addTemplateSensor(versionId, payload),
    onSuccess: (_created, { versionId }) => {
      queryClient.invalidateQueries({ queryKey: templateSensorKeys.list(versionId) });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.detail(versionId) });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.lists() });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.comparisons() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.details() });
    },
  });
};

export const useUpdateTemplateSensorMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      sensorId,
      versionId: _versionId,
      payload,
    }: {
      sensorId: string;
      versionId: string;
      payload: TemplateSensorUpdatePayload;
    }) => updateTemplateSensor(sensorId, payload),
    onSuccess: (_updated, { versionId }) => {
      queryClient.invalidateQueries({ queryKey: templateSensorKeys.list(versionId) });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.detail(versionId) });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.comparisons() });
    },
  });
};

export const useDeleteTemplateSensorMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      sensorId,
      versionId: _versionId,
    }: {
      sensorId: string;
      versionId: string;
    }) => deleteTemplateSensor(sensorId),
    onSuccess: (_res, { versionId }) => {
      queryClient.invalidateQueries({ queryKey: templateSensorKeys.list(versionId) });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.detail(versionId) });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.lists() });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.comparisons() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.details() });
    },
  });
};
