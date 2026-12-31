import axios from 'axios';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { getOrganizations } from '../../organizations/api/organization';
import { getTenants } from '../../tenants/api/tenant';
import { getProjects } from '../../projects/api/project';
import {
  archiveDeviceTemplate,
  createDeviceTemplate,
  duplicateDeviceTemplate,
  getDeviceTemplate,
  listDeviceTemplates,
  updateDeviceTemplate,
} from '../api/deviceTemplateApi';
import type {
  DeviceTemplateArchivePayload,
  DeviceTemplateCreatePayload,
  DeviceTemplateDuplicatePayload,
  DeviceTemplateListParams,
  DeviceTemplateUpdatePayload,
} from '../types';

export function shouldRetryTemplateQuery(failureCount: number, error: unknown): boolean {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status;
    if (status === 401 || status === 403 || status === 404) {
      return false;
    }
  }
  return failureCount < 1;
}

export const deviceTemplateKeys = {
  all: ['device-templates'] as const,
  lists: () => [...deviceTemplateKeys.all, 'list'] as const,
  list: (params: DeviceTemplateListParams) => [...deviceTemplateKeys.lists(), params] as const,
  counts: (projectId?: string) => [...deviceTemplateKeys.all, 'counts', projectId ?? 'all'] as const,
  details: () => [...deviceTemplateKeys.all, 'detail'] as const,
  detail: (templateId: string) => [...deviceTemplateKeys.details(), templateId] as const,
};

export const useDeviceTemplatesQuery = (
  params: DeviceTemplateListParams = {},
  enabled = true
) => {
  return useQuery({
    queryKey: deviceTemplateKeys.list(params),
    queryFn: () => listDeviceTemplates(params),
    enabled,
    retry: shouldRetryTemplateQuery,
  });
};

/**
 * Fetches accurate server-side total counts per template status using page_size=1
 * instead of deriving totals from the currently loaded page.
 */
export const useDeviceTemplateCountsQuery = (projectId?: string, enabled = true) => {
  return useQuery({
    queryKey: deviceTemplateKeys.counts(projectId),
    queryFn: async () => {
      const [all, active, deprecated, archived] = await Promise.all([
        listDeviceTemplates({ project_id: projectId, page: 1, page_size: 1 }),
        listDeviceTemplates({ project_id: projectId, status: 'ACTIVE', page: 1, page_size: 1 }),
        listDeviceTemplates({ project_id: projectId, status: 'DEPRECATED', page: 1, page_size: 1 }),
        listDeviceTemplates({ project_id: projectId, status: 'ARCHIVED', page: 1, page_size: 1 }),
      ]);
      return {
        total: all.total,
        active: active.total,
        deprecated: deprecated.total,
        archived: archived.total,
      };
    },
    enabled,
    retry: shouldRetryTemplateQuery,
  });
};

export const useDeviceTemplateQuery = (templateId: string, enabled = true) => {
  return useQuery({
    queryKey: deviceTemplateKeys.detail(templateId),
    queryFn: () => getDeviceTemplate(templateId),
    enabled: enabled && Boolean(templateId),
    retry: shouldRetryTemplateQuery,
  });
};

export const useCreateDeviceTemplateMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: DeviceTemplateCreatePayload) => createDeviceTemplate(payload),
    onSuccess: (created) => {
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.lists() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.counts() });
      queryClient.setQueryData(deviceTemplateKeys.detail(created.id), created);
    },
  });
};

export const useUpdateDeviceTemplateMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      templateId,
      payload,
    }: {
      templateId: string;
      payload: DeviceTemplateUpdatePayload;
    }) => updateDeviceTemplate(templateId, payload),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.lists() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.counts() });
      queryClient.setQueryData(deviceTemplateKeys.detail(updated.id), updated);
    },
  });
};

export const useDuplicateDeviceTemplateMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      templateId,
      payload,
    }: {
      templateId: string;
      payload: DeviceTemplateDuplicatePayload;
    }) => duplicateDeviceTemplate(templateId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.lists() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.counts() });
    },
  });
};

export const useArchiveDeviceTemplateMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      templateId,
      payload,
    }: {
      templateId: string;
      payload?: DeviceTemplateArchivePayload;
    }) => archiveDeviceTemplate(templateId, payload),
    onSuccess: (archived) => {
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.lists() });
      queryClient.invalidateQueries({ queryKey: deviceTemplateKeys.counts() });
      queryClient.setQueryData(deviceTemplateKeys.detail(archived.id), archived);
    },
  });
};

export interface TemplateHierarchyLookup {
  organizations: Array<{ id: string; name: string; code?: string }>;
  tenants: Array<{ id: string; name: string; code?: string; organization_id: string }>;
  projects: Array<{ id: string; name: string; code?: string; tenant_id: string; organization_id: string }>;
  projectNames: Record<string, string>;
}

async function fetchTemplateHierarchy(): Promise<TemplateHierarchyLookup> {
  const orgRes = await getOrganizations(1, 200, {});
  const organizations = (orgRes.items ?? []).map((o) => ({
    id: o.id,
    name: o.name,
    code: o.code,
  }));

  const tenants: TemplateHierarchyLookup['tenants'] = [];
  const tenantResults = await Promise.allSettled(
    organizations.map(async (org) => {
      const res = await getTenants(org.id, 1, 200, {});
      return (res.items ?? []).map((t) => ({
        id: t.id,
        name: t.name,
        code: t.code,
        organization_id: org.id,
      }));
    })
  );
  for (const r of tenantResults) {
    if (r.status === 'fulfilled') tenants.push(...r.value);
  }

  const projects: TemplateHierarchyLookup['projects'] = [];
  const projectNames: Record<string, string> = {};
  const projectResults = await Promise.allSettled(
    tenants.map(async (tenant) => {
      const res = await getProjects(tenant.id, 1, 200, {});
      return (res.items ?? []).map((p) => ({
        id: p.id,
        name: p.name,
        code: p.code,
        tenant_id: tenant.id,
        organization_id: tenant.organization_id,
      }));
    })
  );
  for (const r of projectResults) {
    if (r.status === 'fulfilled') {
      for (const p of r.value) {
        projects.push(p);
        projectNames[p.id] = p.name;
      }
    }
  }

  return { organizations, tenants, projects, projectNames };
}

export const useTemplateHierarchyQuery = (enabled = true) => {
  return useQuery({
    queryKey: [...deviceTemplateKeys.all, 'hierarchy'] as const,
    queryFn: fetchTemplateHierarchy,
    enabled,
    staleTime: 60_000,
    retry: shouldRetryTemplateQuery,
  });
};
