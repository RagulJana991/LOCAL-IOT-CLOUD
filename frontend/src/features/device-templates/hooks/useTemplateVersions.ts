import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  compareTemplateVersions,
  createTemplateVersion,
  deprecateTemplateVersion,
  getTemplateVersion,
  listTemplateVersions,
  publishTemplateVersion,
  updateTemplateVersion,
} from '../api/deviceTemplateApi';
import type {
  TemplateVersionCreatePayload,
  TemplateVersionDeprecatePayload,
  TemplateVersionPublishPayload,
  TemplateVersionStatus,
  TemplateVersionUpdatePayload,
} from '../types';
import { deviceTemplateKeys, shouldRetryTemplateQuery } from './useDeviceTemplates';

export const templateVersionKeys = {
  all: ['template-versions'] as const,
  lists: () => [...templateVersionKeys.all, 'list'] as const,
  list: (templateId: string, status?: TemplateVersionStatus) =>
    [...templateVersionKeys.lists(), templateId, status ?? 'all'] as const,
  details: () => [...templateVersionKeys.all, 'detail'] as const,
  detail: (versionId: string) => [...templateVersionKeys.details(), versionId] as const,
  comparisons: () => [...templateVersionKeys.all, 'compare'] as const,
  compare: (sourceId: string, targetId: string) =>
    [...templateVersionKeys.comparisons(), sourceId, targetId] as const,
};

export const useTemplateVersionsQuery = (
  templateId: string,
  status?: TemplateVersionStatus,
  enabled = true
) => {
  return useQuery({
    queryKey: templateVersionKeys.list(templateId, status),
    queryFn: () => listTemplateVersions(templateId, status),
    enabled: enabled && Boolean(templateId),
    retry: shouldRetryTemplateQuery,
  });
};

export const useTemplateVersionQuery = (versionId: string, enabled = true) => {
  return useQuery({
    queryKey: templateVersionKeys.detail(versionId),
    queryFn: () => getTemplateVersion(versionId),
    enabled: enabled && Boolean(versionId),
    retry: shouldRetryTemplateQuery,
  });
};

export const useTemplateVersionCompareQuery = (
  sourceVersionId: string,
  targetVersionId: string,
  enabled = true
) => {
  return useQuery({
    queryKey: templateVersionKeys.compare(sourceVersionId, targetVersionId),
    queryFn: () => compareTemplateVersions(sourceVersionId, targetVersionId),
    enabled:
      enabled &&
      Boolean(sourceVersionId) &&
      Boolean(targetVersionId) &&
      sourceVersionId !== targetVersionId,
    retry: shouldRetryTemplateQuery,
  });
};

export const useCreateTemplateVersionMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      templateId,
      payload,
    }: {
      templateId: string;
      payload: TemplateVersionCreatePayload;
    }) => createTemplateVersion(templateId, payload),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.lists() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.detail(created.template_id) });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.lists() });
      queryClient.setQueryData(templateVersionKeys.detail(created.id), created);
    },
  });
};

export const useUpdateTemplateVersionMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      versionId,
      payload,
    }: {
      versionId: string;
      payload: TemplateVersionUpdatePayload;
    }) => updateTemplateVersion(versionId, payload),
    onSuccess: (updated) => {
      queryClient.setQueryData(templateVersionKeys.detail(updated.id), updated);
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.lists() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.detail(updated.template_id) });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.lists() });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.comparisons() });
    },
  });
};

export const usePublishTemplateVersionMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      versionId,
      payload,
    }: {
      versionId: string;
      payload?: TemplateVersionPublishPayload;
    }) => publishTemplateVersion(versionId, payload),
    onSuccess: (published) => {
      queryClient.setQueryData(templateVersionKeys.detail(published.id), published);
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.lists() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.detail(published.template_id) });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.lists() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.counts() });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.comparisons() });
    },
  });
};

export const useDeprecateTemplateVersionMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      versionId,
      payload,
    }: {
      versionId: string;
      payload?: TemplateVersionDeprecatePayload;
    }) => deprecateTemplateVersion(versionId, payload),
    onSuccess: (deprecated) => {
      queryClient.setQueryData(templateVersionKeys.detail(deprecated.id), deprecated);
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.lists() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.detail(deprecated.template_id) });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.lists() });
      queryClient.invalidateQueries({ queryKey: templateVersionKeys.comparisons() });
    },
  });
};
