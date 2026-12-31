import type { FC } from 'react';
import { useNavigate, useSearchParams } from 'react-router';
import { Alert, Box, Button, Skeleton } from '@mui/material';
import { ArrowBack as BackIcon } from '@mui/icons-material';
import { PageHeader } from '../components/PageHeader';
import { useAuthStore } from '../features/auth/store/useAuthStore';
import {
  useDeviceTemplateQuery,
  useTemplateHierarchyQuery,
} from '../features/device-templates/hooks/useDeviceTemplates';
import { useTemplateVersionQuery } from '../features/device-templates/hooks/useTemplateVersions';
import { TemplateAccessDenied } from '../features/device-templates/components/TemplateAccessDenied';
import { TemplateWizard } from '../features/device-templates/components/TemplateWizard';
import { canManageTemplates } from '../features/device-templates/utils/templateFormatting';

export const DeviceTemplateCreatePage: FC = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const user = useAuthStore((state) => state.user);
  const canManage = canManageTemplates(user?.role);

  const resumeTemplateId = searchParams.get('templateId') || '';
  const resumeVersionId = searchParams.get('versionId') || '';

  const hierarchyQuery = useTemplateHierarchyQuery(canManage);
  const resumeTemplateQuery = useDeviceTemplateQuery(
    resumeTemplateId,
    canManage && Boolean(resumeTemplateId)
  );
  const resumeVersionQuery = useTemplateVersionQuery(
    resumeVersionId,
    canManage && Boolean(resumeVersionId)
  );

  if (!canManage) {
    return (
      <TemplateAccessDenied
        title="Administrator Access Required"
        description="Only Super Admin and Org Admin accounts can create or edit device templates."
        backPath="/device-templates"
        backLabel="Back to Template Library"
      />
    );
  }

  const loading =
    hierarchyQuery.isLoading ||
    (Boolean(resumeTemplateId) && resumeTemplateQuery.isLoading) ||
    (Boolean(resumeVersionId) && resumeVersionQuery.isLoading);

  const resumeImmutable =
    resumeVersionQuery.data && resumeVersionQuery.data.status !== 'DRAFT';

  return (
    <Box>
      <PageHeader
        title={resumeTemplateId ? 'Resume Draft Template' : 'Create Device Template'}
        subtitle="Configure reusable protocol defaults, sensors, Modbus register mappings, capabilities, and metadata."
        action={
          <Button
            variant="outlined"
            startIcon={<BackIcon />}
            onClick={() => navigate('/device-templates')}
          >
            Back to Library
          </Button>
        }
      />

      {resumeImmutable && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          This version is <strong>{resumeVersionQuery.data?.status}</strong> and immutable. Return
          to the template details page to create a new DRAFT version instead.
        </Alert>
      )}

      {loading ? (
        <Skeleton variant="rounded" height={420} />
      ) : (
        !resumeImmutable && (
          <TemplateWizard
            key={`${resumeTemplateQuery.data?.id ?? 'new'}:${resumeVersionQuery.data?.id ?? 'v1'}`}
            organizations={hierarchyQuery.data?.organizations ?? []}
            tenants={hierarchyQuery.data?.tenants ?? []}
            projects={hierarchyQuery.data?.projects ?? []}
            resumeTemplate={resumeTemplateQuery.data ?? null}
            resumeVersion={resumeVersionQuery.data ?? null}
          />
        )
      )}
    </Box>
  );
};
