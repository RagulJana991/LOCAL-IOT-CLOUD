import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useSnackbar } from 'notistack';
import {
  getProjects,
  getProjectById,
  createProject,
  updateProject,
  deleteProject,
} from '../api/project';
import type { ProjectCreate, ProjectUpdate, ProjectFilter } from '../types';

// Query Keys
export const projectKeys = {
  all: ['projects'] as const,
  lists: () => [...projectKeys.all, 'list'] as const,
  list: (tenantId: string, page: number, pageSize: number, filters: ProjectFilter) =>
    [...projectKeys.lists(), { tenantId, page, pageSize, ...filters }] as const,
  details: () => [...projectKeys.all, 'detail'] as const,
  detail: (id: string) => [...projectKeys.details(), id] as const,
};

// Hooks
export const useProjectsQuery = (
  tenantId: string,
  page: number,
  pageSize: number,
  filters: ProjectFilter = {}
) => {
  return useQuery({
    queryKey: projectKeys.list(tenantId, page, pageSize, filters),
    queryFn: () => getProjects(tenantId, page, pageSize, filters),
    enabled: !!tenantId,
    placeholderData: (previousData) => previousData,
  });
};

export const useProjectDetailsQuery = (id: string) => {
  return useQuery({
    queryKey: projectKeys.detail(id),
    queryFn: () => getProjectById(id),
    enabled: !!id,
  });
};

export const useCreateProjectMutation = (tenantId: string) => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: ProjectCreate) => createProject(tenantId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: projectKeys.lists() });
    },
  });
};

export const useUpdateProjectMutation = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: ProjectUpdate }) => updateProject(id, data),
    onSuccess: (updatedProject) => {
      queryClient.invalidateQueries({ queryKey: projectKeys.lists() });
      queryClient.setQueryData(projectKeys.detail(updatedProject.id), updatedProject);
    },
  });
};

export const useDeleteProjectMutation = () => {
  const queryClient = useQueryClient();
  const { enqueueSnackbar } = useSnackbar();

  return useMutation({
    mutationFn: (id: string) => deleteProject(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: projectKeys.lists() });
      queryClient.invalidateQueries({ queryKey: ['gateways'] });
      queryClient.invalidateQueries({ queryKey: ['devices'] });
      queryClient.invalidateQueries({ queryKey: ['sensors'] });
      queryClient.invalidateQueries({ queryKey: ['dashboards'] });
      queryClient.invalidateQueries({ queryKey: ['rules'] });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'live-status'] });
      queryClient.invalidateQueries({ queryKey: ['analytics', 'overview'] });
      enqueueSnackbar('Project deleted successfully', { variant: 'success' });
    },
    onError: (error: any) => {
      enqueueSnackbar(
        error.response?.data?.message || error.response?.data?.detail || 'Failed to delete project',
        { variant: 'error' }
      );
    },
  });
};
