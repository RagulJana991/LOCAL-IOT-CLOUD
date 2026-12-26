import axios from 'axios';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { getOrganizations } from '../../organizations/api/organization';
import { getTenants } from '../../tenants/api/tenant';
import { getProjects } from '../../projects/api/project';
import { getGateways } from '../../gateways/api/gateway';
import {
  createEnrollmentToken,
  listDeviceEnrollments,
  listEnrollmentTokens,
  revokeEnrollmentToken,
} from '../api/enrollmentApi';
import type {
  EnrollmentHierarchyLookup,
  EnrollmentListParams,
  EnrollmentTokenCreatePayload,
  EnrollmentTokenListParams,
  ResolvedGatewayInfo,
  ResolvedProjectInfo,
} from '../types';

export const enrollmentKeys = {
  all: ['enrollment'] as const,
  tokens: () => [...enrollmentKeys.all, 'tokens'] as const,
  tokenList: (params: EnrollmentTokenListParams) => [...enrollmentKeys.tokens(), params] as const,
  enrollments: () => [...enrollmentKeys.all, 'enrollments'] as const,
  enrollmentList: (params: EnrollmentListParams) => [...enrollmentKeys.enrollments(), params] as const,
  hierarchy: () => [...enrollmentKeys.all, 'hierarchy'] as const,
};

const PAGE_SIZE = 200;

function shouldRetryEnrollmentQuery(failureCount: number, error: unknown): boolean {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status;
    if (status === 401 || status === 403 || status === 404) {
      return false;
    }
  }
  return failureCount < 1;
}

export const useEnrollmentTokensQuery = (
  params: EnrollmentTokenListParams = {},
  enabled = true
) => {
  return useQuery({
    queryKey: enrollmentKeys.tokenList(params),
    queryFn: () => listEnrollmentTokens(params),
    enabled,
    retry: shouldRetryEnrollmentQuery,
  });
};

export const useDeviceEnrollmentsQuery = (
  params: EnrollmentListParams = {},
  enabled = true
) => {
  return useQuery({
    queryKey: enrollmentKeys.enrollmentList(params),
    queryFn: () => listDeviceEnrollments(params),
    enabled,
    retry: shouldRetryEnrollmentQuery,
  });
};

export const useCreateEnrollmentTokenMutation = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: EnrollmentTokenCreatePayload) => createEnrollmentToken(payload),
    // Minimize plaintext secret retention inside TanStack Query's mutation cache.
    gcTime: 0,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: enrollmentKeys.tokens() });
    },
  });
};

export const useRevokeEnrollmentTokenMutation = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (tokenRecordId: string) => revokeEnrollmentToken(tokenRecordId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: enrollmentKeys.tokens() });
    },
  });
};

async function fetchAuthorizedHierarchy(): Promise<EnrollmentHierarchyLookup> {
  const orgRes = await getOrganizations(1, PAGE_SIZE, {});
  const organizations = (orgRes.items ?? []).map((o) => ({
    id: o.id,
    name: o.name,
    code: o.code,
  }));

  const tenants: EnrollmentHierarchyLookup['tenants'] = [];
  const tenantResults = await Promise.allSettled(
    organizations.map(async (org) => {
      const res = await getTenants(org.id, 1, PAGE_SIZE, {});
      return (res.items ?? []).map((t) => ({
        id: t.id,
        name: t.name,
        code: t.code,
        organization_id: org.id,
        organization_name: org.name,
      }));
    })
  );

  const tenantMeta: Array<{
    id: string;
    name: string;
    code: string;
    organization_id: string;
    organization_name: string;
  }> = [];

  for (const r of tenantResults) {
    if (r.status === 'fulfilled') {
      for (const item of r.value) {
        tenants.push({
          id: item.id,
          name: item.name,
          code: item.code,
          organization_id: item.organization_id,
        });
        tenantMeta.push(item);
      }
    }
  }

  const projects: ResolvedProjectInfo[] = [];
  const projectsById: Record<string, ResolvedProjectInfo> = {};

  const projectResults = await Promise.allSettled(
    tenantMeta.map(async (tenant) => {
      const res = await getProjects(tenant.id, 1, PAGE_SIZE, {});
      return (res.items ?? []).map((p): ResolvedProjectInfo => ({
        id: p.id,
        name: p.name,
        code: p.code,
        tenant_id: tenant.id,
        tenant_name: tenant.name,
        organization_id: tenant.organization_id,
        organization_name: tenant.organization_name,
      }));
    })
  );

  for (const r of projectResults) {
    if (r.status === 'fulfilled') {
      for (const project of r.value) {
        projects.push(project);
        projectsById[project.id] = project;
      }
    }
  }

  const gateways: ResolvedGatewayInfo[] = [];
  const gatewaysById: Record<string, ResolvedGatewayInfo> = {};

  const gatewayResults = await Promise.allSettled(
    projects.map(async (project) => {
      const res = await getGateways(project.id, 1, PAGE_SIZE, {});
      return (res.items ?? []).map((g): ResolvedGatewayInfo => ({
        id: g.id,
        name: g.name,
        code: g.code,
        protocol: g.protocol,
        project_id: project.id,
        project_name: project.name,
        tenant_id: project.tenant_id,
        tenant_name: project.tenant_name,
        organization_id: project.organization_id,
        organization_name: project.organization_name,
      }));
    })
  );

  for (const r of gatewayResults) {
    if (r.status === 'fulfilled') {
      for (const gateway of r.value) {
        gateways.push(gateway);
        gatewaysById[gateway.id] = gateway;
      }
    }
  }

  return {
    organizations,
    tenants,
    projects,
    gateways,
    projectsById,
    gatewaysById,
  };
}

export const useEnrollmentHierarchyQuery = (enabled = true) => {
  return useQuery({
    queryKey: enrollmentKeys.hierarchy(),
    queryFn: fetchAuthorizedHierarchy,
    enabled,
    staleTime: 60_000,
    retry: shouldRetryEnrollmentQuery,
  });
};
