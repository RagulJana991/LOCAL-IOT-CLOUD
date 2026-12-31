import { useEffect, useMemo, useState, type FC } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router';
import {
  Alert,
  Box,
  Button,
  FormControl,
  Grid,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  Skeleton,
} from '@mui/material';
import { ArrowBack as BackIcon } from '@mui/icons-material';
import { PageHeader } from '../components/PageHeader';
import { useAuthStore } from '../features/auth/store/useAuthStore';
import { useDeviceTemplateQuery } from '../features/device-templates/hooks/useDeviceTemplates';
import { useTemplateVersionCompareQuery } from '../features/device-templates/hooks/useTemplateVersions';
import { TemplateAccessDenied } from '../features/device-templates/components/TemplateAccessDenied';
import { TemplateVersionComparison } from '../features/device-templates/components/TemplateVersionComparison';
import {
  canReadTemplates,
  extractApiErrorMessage,
} from '../features/device-templates/utils/templateFormatting';

export const DeviceTemplateComparePage: FC = () => {
  const { templateId = '' } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const user = useAuthStore((state) => state.user);
  const canRead = canReadTemplates(user?.role);

  const [sourceId, setSourceId] = useState(searchParams.get('source') || '');
  const [targetId, setTargetId] = useState(searchParams.get('target') || '');

  const templateQuery = useDeviceTemplateQuery(templateId, canRead);
  const versions = useMemo(
    () => templateQuery.data?.versions ?? [],
    [templateQuery.data?.versions]
  );

  useEffect(() => {
    if (versions.length >= 2) {
      if (!sourceId) setSourceId(versions[1].id);
      if (!targetId) setTargetId(versions[0].id);
    }
  }, [versions, sourceId, targetId]);

  const compareQuery = useTemplateVersionCompareQuery(
    sourceId,
    targetId,
    canRead && Boolean(sourceId) && Boolean(targetId) && sourceId !== targetId
  );

  if (!canRead) {
    return (
      <TemplateAccessDenied
        title="Device Template Access Denied"
        description="Your account does not have permission to compare template versions."
      />
    );
  }

  return (
    <Box>
      <PageHeader
        title="Compare Template Versions"
        subtitle={
          templateQuery.data
            ? `${templateQuery.data.name} (${templateQuery.data.code})`
            : 'Side-by-side configuration, capability, metadata, and sensor diff.'
        }
        action={
          <Button
            variant="outlined"
            startIcon={<BackIcon />}
            onClick={() => navigate(`/device-templates/${templateId}`)}
          >
            Back to Template
          </Button>
        }
      />

      <Paper variant="outlined" sx={{ p: 2.5, mb: 3 }}>
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, sm: 6 }}>
            <FormControl fullWidth size="small">
              <InputLabel>Source Version</InputLabel>
              <Select
                label="Source Version"
                value={sourceId}
                onChange={(e) => setSourceId(e.target.value)}
              >
                {versions.map((v) => (
                  <MenuItem key={v.id} value={v.id}>
                    v{v.version_number} ({v.version_label}) — {v.status}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <FormControl fullWidth size="small">
              <InputLabel>Target Version</InputLabel>
              <Select
                label="Target Version"
                value={targetId}
                onChange={(e) => setTargetId(e.target.value)}
              >
                {versions.map((v) => (
                  <MenuItem key={v.id} value={v.id}>
                    v{v.version_number} ({v.version_label}) — {v.status}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>
        </Grid>
      </Paper>

      {versions.length < 2 && !templateQuery.isLoading && (
        <Alert severity="info">
          At least two versions are required to perform a version comparison.
        </Alert>
      )}

      {sourceId && targetId && sourceId === targetId && (
        <Alert severity="warning">Select two different versions to compare.</Alert>
      )}

      {compareQuery.isLoading && <Skeleton variant="rounded" height={280} />}

      {compareQuery.isError && (
        <Alert severity="error">
          {extractApiErrorMessage(compareQuery.error, 'Failed to compare template versions.')}
        </Alert>
      )}

      {compareQuery.data && <TemplateVersionComparison comparison={compareQuery.data} />}
    </Box>
  );
};
