import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useSnackbar } from 'notistack';
import {
  getTenants,
  getTenantById,
  createTenant,
  updateTenant,
  deleteTenant,
} from '../api/tenant';
import type { TenantFilter, TenantCreate, TenantUpdate } from '../types';

// ── List ─────────────────────────────────────────────────────────────────────

export const useTenantsQuery = (
  organizationId: string,
  page: number,
  pageSize: number,
  filters: TenantFilter
) =>
  useQuery({
    queryKey: ['tenants', organizationId, page, pageSize, filters],
    queryFn: () => getTenants(organizationId, page, pageSize, filters),
    enabled: !!organizationId,
  });

// ── Single ────────────────────────────────────────────────────────────────────

export const useTenantQuery = (tenantId: string, enabled = true) =>
  useQuery({
    queryKey: ['tenants', tenantId],
    queryFn: () => getTenantById(tenantId),
    enabled: !!tenantId && enabled,
  });

// ── Create ────────────────────────────────────────────────────────────────────

export const useCreateTenantMutation = (organizationId: string) => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: TenantCreate) => createTenant(organizationId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tenants', organizationId] });
    },
  });
};

// ── Update ────────────────────────────────────────────────────────────────────

export const useUpdateTenantMutation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: TenantUpdate }) =>
      updateTenant(id, data),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['tenants'] });
      queryClient.invalidateQueries({ queryKey: ['tenants', data.id] });
    },
  });
};

// ── Delete ────────────────────────────────────────────────────────────────────

export const useDeleteTenantMutation = (_organizationId: string) => {
  const queryClient = useQueryClient();
  const { enqueueSnackbar } = useSnackbar();
  return useMutation({
    mutationFn: deleteTenant,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tenants'] });
      queryClient.invalidateQueries({ queryKey: ['projects'] });
      queryClient.invalidateQueries({ queryKey: ['gateways'] });
      queryClient.invalidateQueries({ queryKey: ['devices'] });
      queryClient.invalidateQueries({ queryKey: ['sensors'] });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'live-status'] });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'overview'] });
      enqueueSnackbar('Tenant deleted successfully', { variant: 'success' });
    },
    onError: (error: any) => {
      enqueueSnackbar(
        error.response?.data?.message || error.response?.data?.detail || 'Failed to delete tenant',
        { variant: 'error' }
      );
    },
  });
};
