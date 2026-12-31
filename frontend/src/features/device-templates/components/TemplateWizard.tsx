import { useEffect, useMemo, useRef, useState, type FC } from 'react';
import { useNavigate } from 'react-router';
import { useSnackbar } from 'notistack';
import {
  Alert,
  Box,
  Button,
  Paper,
  Stack,
  Step,
  StepLabel,
  Stepper,
  Typography,
} from '@mui/material';
import {
  ArrowBack as BackIcon,
  ArrowForward as NextIcon,
  Publish as PublishIcon,
  SaveOutlined as SaveIcon,
} from '@mui/icons-material';
import {
  useCreateDeviceTemplateMutation,
  useUpdateDeviceTemplateMutation,
} from '../hooks/useDeviceTemplates';
import {
  usePublishTemplateVersionMutation,
  useUpdateTemplateVersionMutation,
} from '../hooks/useTemplateVersions';
import {
  addTemplateSensor,
  deleteTemplateSensor,
  updateTemplateSensor,
} from '../api/deviceTemplateApi';
import type {
  DeviceTemplateDetail,
  TemplateCapability,
  TemplateMetadataSchema,
  TemplateSensorCreatePayload,
  TemplateSensorUpdatePayload,
  TemplateVersionDetail,
} from '../types';
import {
  buildTemplateSensorCreatePayload,
  buildTemplateSensorUpdatePayload,
} from '../utils/templateSensorPayload';
import {
  extractApiErrorMessage,
  isIndustrialProtocol,
  isModbusProtocol,
} from '../utils/templateFormatting';
import {
  TEMPLATE_CODE_RE,
  analyzeRegisterAllocations,
  findForbiddenValueReason,
  getDefaultProtocolConfig,
  validateMetadataSchemaDraft,
  validateSensorDraft,
} from '../utils/templateValidation';
import { TemplateGeneralInfo, type GeneralInfoValue } from './TemplateGeneralInfo';
import { TemplateClassification, type ClassificationValue } from './TemplateClassification';
import { ProtocolConfigurationEditor } from './ProtocolConfigurationEditor';
import { TemplateSensorEditor, type EditableTemplateSensor } from './TemplateSensorEditor';
import { RegisterMappingEditor } from './RegisterMappingEditor';
import { CapabilityEditor } from './CapabilityEditor';
import { MetadataSchemaEditor } from './MetadataSchemaEditor';
import { TemplateReview } from './TemplateReview';

const WIZARD_STEPS = [
  'General Info',
  'Classification',
  'Protocol Config',
  'Sensors',
  'Register Mapping',
  'Capabilities & Metadata',
  'Review & Publish',
];

interface TemplateWizardProps {
  organizations: Array<{ id: string; name: string }>;
  tenants: Array<{ id: string; name: string; organization_id: string }>;
  projects: Array<{ id: string; name: string; tenant_id: string }>;
  resumeTemplate?: DeviceTemplateDetail | null;
  resumeVersion?: TemplateVersionDetail | null;
}

export const TemplateWizard: FC<TemplateWizardProps> = ({
  organizations,
  tenants,
  projects,
  resumeTemplate = null,
  resumeVersion = null,
}) => {
  const navigate = useNavigate();
  const { enqueueSnackbar } = useSnackbar();

  const createTemplateMutation = useCreateDeviceTemplateMutation();
  const updateTemplateMutation = useUpdateDeviceTemplateMutation();
  const updateVersionMutation = useUpdateTemplateVersionMutation();
  const publishVersionMutation = usePublishTemplateVersionMutation();

  const submittingRef = useRef(false);
  const [activeStep, setActiveStep] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const [stepErrors, setStepErrors] = useState<Record<string, string>>({});

  // Persisted draft identity retained across partial-failure retries so we never
  // create a duplicate template or second initial draft version.
  const [savedTemplateId, setSavedTemplateId] = useState<string | null>(resumeTemplate?.id ?? null);
  const [savedVersionId, setSavedVersionId] = useState<string | null>(resumeVersion?.id ?? null);

  const [general, setGeneral] = useState<GeneralInfoValue>(() => ({
    orgId: '',
    tenantId: '',
    projectId: resumeTemplate?.project_id ?? '',
    name: resumeTemplate?.name ?? '',
    code: resumeTemplate?.code ?? '',
    manufacturer: resumeTemplate?.manufacturer ?? '',
    model: resumeTemplate?.model ?? '',
    description: resumeTemplate?.description ?? '',
  }));

  const [classification, setClassification] = useState<ClassificationValue>(() => ({
    deviceCategory: resumeTemplate?.device_category ?? 'INDUSTRIAL',
    managementMethod: resumeVersion?.management_method ?? 'GATEWAY_MANAGED',
    connectivityProtocol: resumeVersion?.connectivity_protocol ?? 'MODBUS_TCP',
    gatewayTransportProtocol: resumeVersion?.gateway_transport_protocol ?? 'MQTT',
    versionLabel: resumeVersion?.version_label ?? '1.0.0',
  }));

  const [protocolConfig, setProtocolConfig] = useState<Record<string, unknown>>(() =>
    resumeVersion?.protocol_config
      ? { ...resumeVersion.protocol_config }
      : getDefaultProtocolConfig('MODBUS_TCP')
  );

  const [sensors, setSensors] = useState<EditableTemplateSensor[]>(() =>
    (resumeVersion?.sensors ?? []).map((s) => ({
      id: s.id,
      localKey: s.id,
      code: s.code,
      name: s.name,
      sensor_type: s.sensor_type,
      unit: s.unit,
      data_type: s.data_type,
      min_value: s.min_value,
      max_value: s.max_value,
      default_value: s.default_value,
      sampling_interval: s.sampling_interval,
      calibration_scale: s.calibration_scale,
      calibration_offset: s.calibration_offset,
      register_mapping: s.register_mapping,
      is_required: s.is_required,
      display_order: s.display_order,
    }))
  );

  const [capabilities, setCapabilities] = useState<TemplateCapability[]>(
    () => resumeVersion?.capabilities ?? ['TELEMETRY', 'HEARTBEAT']
  );

  const [metadataSchema, setMetadataSchema] = useState<TemplateMetadataSchema | null>(
    () => resumeVersion?.metadata_schema ?? null
  );

  // Track unsaved changes to warn before closing/refreshing the browser tab.
  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => {
      if (!dirty) return;
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [dirty]);

  // Auto-resolve org/tenant when resuming a draft or when projects list loads.
  useEffect(() => {
    if (general.projectId && !general.tenantId && projects.length > 0) {
      const p = projects.find((pr) => pr.id === general.projectId);
      if (p) {
        const t = tenants.find((tn) => tn.id === p.tenant_id);
        setGeneral((prev) => ({
          ...prev,
          tenantId: p.tenant_id,
          orgId: t?.organization_id ?? prev.orgId,
        }));
      }
    }
  }, [general.projectId, general.tenantId, projects, tenants]);

  const projectName = useMemo(
    () => projects.find((p) => p.id === general.projectId)?.name,
    [projects, general.projectId]
  );

  const validateGeneralStep = (): Record<string, string> => {
    const errs: Record<string, string> = {};
    if (!general.projectId) errs.projectId = 'Please select a project.';
    if (general.name.trim().length < 2) errs.name = 'Template name must be at least 2 characters.';
    if (!TEMPLATE_CODE_RE.test(general.code.trim().toUpperCase())) {
      errs.code = 'Template code must be 2–64 chars (letters, digits, ., _, -).';
    }
    if (general.description) {
      const reason = findForbiddenValueReason(general.description);
      if (reason) errs.description = reason;
    }
    return errs;
  };

  const allValidationIssues = useMemo(() => {
    const issues: string[] = [];
    const genErrs = validateGeneralStep();
    issues.push(...Object.values(genErrs));
    for (const s of sensors) {
      const sErrs = validateSensorDraft(s, classification.connectivityProtocol);
      for (const msg of Object.values(sErrs)) {
        issues.push(`Sensor ${s.code}: ${msg}`);
      }
    }
    if (isModbusProtocol(classification.connectivityProtocol)) {
      const banks = analyzeRegisterAllocations(sensors);
      for (const b of banks) issues.push(...b.conflicts);
    }
    issues.push(...validateMetadataSchemaDraft(metadataSchema));
    return issues;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [general, sensors, classification.connectivityProtocol, metadataSchema]);

  const handleProtocolClassificationChange = (next: ClassificationValue) => {
    const protoChanged = next.connectivityProtocol !== classification.connectivityProtocol;
    setClassification(next);
    setDirty(true);
    if (protoChanged) {
      setProtocolConfig(getDefaultProtocolConfig(next.connectivityProtocol));
    }
  };

  const handleNext = () => {
    setApiError(null);
    if (activeStep === 0) {
      const errs = validateGeneralStep();
      if (Object.keys(errs).length > 0) {
        setStepErrors(errs);
        return;
      }
      setStepErrors({});
    }
    // Skip Register Mapping step cleanly for non-industrial protocols
    if (activeStep === 3 && !isIndustrialProtocol(classification.connectivityProtocol)) {
      setActiveStep(5);
      return;
    }
    setActiveStep((s) => Math.min(s + 1, WIZARD_STEPS.length - 1));
  };

  const handleBack = () => {
    setApiError(null);
    if (activeStep === 5 && !isIndustrialProtocol(classification.connectivityProtocol)) {
      setActiveStep(3);
      return;
    }
    setActiveStep((s) => Math.max(s - 1, 0));
  };

  const persistDraft = async (): Promise<{ templateId: string; versionId: string }> => {
    const genErrs = validateGeneralStep();
    if (Object.keys(genErrs).length > 0) {
      setStepErrors(genErrs);
      setActiveStep(0);
      throw new Error('Please complete required General Information fields first.');
    }

    const cleanProtocolCfg = { ...protocolConfig };
    // Ensure uplink_protocol in protocolConfig matches classification if both exist
    if (isIndustrialProtocol(classification.connectivityProtocol)) {
      if (classification.gatewayTransportProtocol) {
        cleanProtocolCfg.uplink_protocol = classification.gatewayTransportProtocol;
      } else {
        delete cleanProtocolCfg.uplink_protocol;
      }
    }

    let templateId = savedTemplateId;
    let versionId = savedVersionId;

    if (!templateId || !versionId) {
      const created = await createTemplateMutation.mutateAsync({
        project_id: general.projectId,
        code: general.code.trim().toUpperCase(),
        name: general.name.trim(),
        description: general.description.trim() || null,
        device_category: classification.deviceCategory,
        manufacturer: general.manufacturer.trim() || null,
        model: general.model.trim() || null,
        initial_version: {
          version_label: classification.versionLabel.trim() || '1.0.0',
          connectivity_protocol: classification.connectivityProtocol,
          gateway_transport_protocol: classification.gatewayTransportProtocol || null,
          management_method: classification.managementMethod,
          protocol_config: cleanProtocolCfg,
          capabilities,
          metadata_schema: metadataSchema,
          change_notes: 'Created via Template Creation Wizard.',
        },
      });
      templateId = created.id;
      versionId = created.versions[0]?.id ?? null;
      if (!versionId) {
        throw new Error('Backend did not return the initial draft version ID.');
      }
      // Retain IDs immediately so a retry after a sensor error won't recreate the template.
      setSavedTemplateId(templateId);
      setSavedVersionId(versionId);
    } else {
      await updateTemplateMutation.mutateAsync({
        templateId,
        payload: {
          name: general.name.trim(),
          description: general.description.trim() || null,
          device_category: classification.deviceCategory,
          manufacturer: general.manufacturer.trim() || null,
          model: general.model.trim() || null,
        },
      });
      await updateVersionMutation.mutateAsync({
        versionId,
        payload: {
          connectivity_protocol: classification.connectivityProtocol,
          gateway_transport_protocol: classification.gatewayTransportProtocol || null,
          management_method: classification.managementMethod,
          protocol_config: cleanProtocolCfg,
          capabilities,
          metadata_schema: metadataSchema,
        },
      });
    }

    // Sync sensors into the single initial DRAFT version.
    const nextSensors: EditableTemplateSensor[] = [];
    for (const s of sensors) {
      const payload = buildTemplateSensorCreatePayload({
        code: s.code,
        name: s.name,
        sensor_type: s.sensor_type ?? 'CUSTOM',
        unit: s.unit ?? null,
        data_type: s.data_type ?? 'number',
        min_value: s.min_value ?? null,
        max_value: s.max_value ?? null,
        default_value: s.default_value ?? null,
        sampling_interval: s.sampling_interval ?? 5,
        calibration_scale: s.calibration_scale ?? 1,
        calibration_offset: s.calibration_offset ?? 0,
        register_mapping: isIndustrialProtocol(classification.connectivityProtocol)
          ? s.register_mapping ?? null
          : null,
        is_required: s.is_required ?? true,
        display_order: s.display_order ?? 0,
      });
      if (s.id) {
        const updated = await updateTemplateSensor(
          s.id,
          buildTemplateSensorUpdatePayload(payload)
        );
        nextSensors.push({ ...payload, id: updated.id, localKey: updated.id });
      } else {
        const added = await addTemplateSensor(versionId, payload);
        nextSensors.push({ ...payload, id: added.id, localKey: added.id });
      }
    }
    setSensors(nextSensors);
    setDirty(false);
    return { templateId, versionId };
  };

  const handleSaveDraft = async () => {
    if (submittingRef.current || saving) return;
    submittingRef.current = true;
    setSaving(true);
    setApiError(null);
    try {
      const { templateId, versionId } = await persistDraft();
      enqueueSnackbar('Draft template saved.', { variant: 'success' });
      navigate(`/device-templates/${templateId}/versions/${versionId}`);
    } catch (err) {
      setApiError(extractApiErrorMessage(err, 'Failed to save draft template.'));
    } finally {
      setSaving(false);
      submittingRef.current = false;
    }
  };

  const handlePublish = async () => {
    if (submittingRef.current || saving) return;
    if (allValidationIssues.length > 0) {
      setApiError('Resolve all validation issues before publishing this template.');
      return;
    }
    submittingRef.current = true;
    setSaving(true);
    setApiError(null);
    try {
      const { templateId, versionId } = await persistDraft();
      await publishVersionMutation.mutateAsync({
        versionId,
        payload: { change_notes: 'Published from Template Creation Wizard.' },
      });
      enqueueSnackbar('Template version published and locked as immutable.', { variant: 'success' });
      navigate(`/device-templates/${templateId}/versions/${versionId}`);
    } catch (err) {
      setApiError(extractApiErrorMessage(err, 'Failed to publish template.'));
    } finally {
      setSaving(false);
      submittingRef.current = false;
    }
  };

  const handleAddSensorLocal = (payload: TemplateSensorCreatePayload) => {
    const key = `local-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setSensors((prev) => [...prev, { ...payload, localKey: key }]);
    setDirty(true);
  };

  const handleUpdateSensorLocal = (
    target: EditableTemplateSensor,
    payload: TemplateSensorUpdatePayload
  ) => {
    setSensors((prev) =>
      prev.map((s) =>
        s.localKey === target.localKey
          ? {
              ...s,
              ...buildTemplateSensorUpdatePayload(payload),
              id: s.id,
              localKey: s.localKey,
            }
          : s
      )
    );
    setDirty(true);
  };

  const handleRemoveSensorLocal = async (target: EditableTemplateSensor) => {
    if (target.id) {
      await deleteTemplateSensor(target.id);
    }
    setSensors((prev) => prev.filter((s) => s.localKey !== target.localKey));
    setDirty(true);
  };

  return (
    <Box>
      <Paper sx={{ p: { xs: 2, sm: 3 }, mb: 3, overflowX: 'auto' }}>
        <Stepper activeStep={activeStep} alternativeLabel>
          {WIZARD_STEPS.map((label, idx) => (
            <Step
              key={label}
              completed={idx < activeStep}
              sx={{ cursor: 'pointer' }}
              onClick={() => {
                if (idx === 4 && !isIndustrialProtocol(classification.connectivityProtocol)) return;
                setActiveStep(idx);
              }}
            >
              <StepLabel>{label}</StepLabel>
            </Step>
          ))}
        </Stepper>
      </Paper>

      {apiError && (
        <Alert severity="error" sx={{ mb: 2.5 }} onClose={() => setApiError(null)}>
          {apiError}
          {savedTemplateId && (
            <Typography variant="caption" sx={{ display: 'block', mt: 0.5 }}>
              Draft ID retained ({savedTemplateId}). Retrying will update the existing draft instead
              of creating a duplicate.
            </Typography>
          )}
        </Alert>
      )}

      <Paper sx={{ p: { xs: 2.5, sm: 3.5 }, mb: 3 }}>
        {activeStep === 0 && (
          <TemplateGeneralInfo
            value={general}
            onChange={(next) => {
              setGeneral(next);
              setDirty(true);
            }}
            organizations={organizations}
            tenants={tenants}
            projects={projects}
            errors={stepErrors}
            lockedIdentity={Boolean(savedTemplateId)}
          />
        )}

        {activeStep === 1 && (
          <TemplateClassification
            value={classification}
            onChange={handleProtocolClassificationChange}
          />
        )}

        {activeStep === 2 && (
          <ProtocolConfigurationEditor
            protocol={classification.connectivityProtocol}
            gatewayTransportProtocol={classification.gatewayTransportProtocol || null}
            value={protocolConfig}
            onChange={(next) => {
              setProtocolConfig(next);
              setDirty(true);
            }}
          />
        )}

        {activeStep === 3 && (
          <TemplateSensorEditor
            protocol={classification.connectivityProtocol}
            sensors={sensors}
            onAdd={handleAddSensorLocal}
            onUpdate={handleUpdateSensorLocal}
            onRemove={handleRemoveSensorLocal}
            busy={saving}
          />
        )}

        {activeStep === 4 && (
          <RegisterMappingEditor
            protocol={classification.connectivityProtocol}
            sensors={sensors}
            onUpdateSensor={handleUpdateSensorLocal}
            busy={saving}
          />
        )}

        {activeStep === 5 && (
          <Stack spacing={3}>
            <CapabilityEditor
              value={capabilities}
              onChange={(next) => {
                setCapabilities(next);
                setDirty(true);
              }}
            />
            <MetadataSchemaEditor
              value={metadataSchema}
              onChange={(next) => {
                setMetadataSchema(next);
                setDirty(true);
              }}
            />
          </Stack>
        )}

        {activeStep === 6 && (
          <TemplateReview
            general={general}
            projectName={projectName}
            classification={classification}
            protocolConfig={protocolConfig}
            sensors={sensors}
            capabilities={capabilities}
            metadataSchema={metadataSchema}
            validationIssues={allValidationIssues}
          />
        )}
      </Paper>

      <Paper sx={{ p: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 1.5 }}>
        <Button
          variant="outlined"
          startIcon={<BackIcon />}
          disabled={activeStep === 0 || saving}
          onClick={handleBack}
        >
          Back
        </Button>

        <Stack direction="row" spacing={1.5} sx={{ flexWrap: 'wrap' }}>
          <Button
            variant="outlined"
            startIcon={<SaveIcon />}
            disabled={saving}
            onClick={handleSaveDraft}
          >
            {saving ? 'Saving…' : 'Save Draft'}
          </Button>

          {activeStep < WIZARD_STEPS.length - 1 ? (
            <Button variant="contained" endIcon={<NextIcon />} onClick={handleNext} disabled={saving}>
              Next
            </Button>
          ) : (
            <Button
              variant="contained"
              color="success"
              startIcon={<PublishIcon />}
              disabled={saving || allValidationIssues.length > 0}
              onClick={handlePublish}
            >
              {saving ? 'Publishing…' : 'Publish Template'}
            </Button>
          )}
        </Stack>
      </Paper>
    </Box>
  );
};
