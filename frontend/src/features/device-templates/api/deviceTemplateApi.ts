import api from '../../../services/api/axios';
import {
  buildTemplateSensorCreatePayload,
  buildTemplateSensorUpdatePayload,
} from '../utils/templateSensorPayload';
import type {
  DeviceTemplateArchivePayload,
  DeviceTemplateCreatePayload,
  DeviceTemplateDetail,
  DeviceTemplateDuplicatePayload,
  DeviceTemplateListParams,
  DeviceTemplateListResponse,
  DeviceTemplateUpdatePayload,
  DeviceFromTemplateCreatePayload,
  DeviceFromTemplatePreviewPayload,
  DeviceTemplateConfigurationResponse,
  DeviceTemplateUpdatesResponse,
  ExistingDeviceTemplateApplyPayload,
  SnapshotType,
  TemplateApplyResultResponse,
  TemplateAssignmentCreatePayload,
  TemplateAssignmentHistoryResponse,
  TemplateAssignmentResponse,
  TemplateInheritancePlanResponse,
  TemplatePreviewRequestPayload,
  TemplatePreviewResponse,
  TemplateRollbackApplyPayload,
  TemplateRollbackPreviewPayload,
  TemplateRollbackPreviewResponse,
  TemplateRollbackResultResponse,
  TemplateSensor,
  TemplateSensorCreatePayload,
  TemplateSensorUpdatePayload,
  TemplateSnapshotListResponse,
  TemplateUpgradeApplyPayload,
  TemplateUpgradePreviewPayload,
  TemplateUpgradePreviewResponse,
  TemplateUpgradeResultResponse,
  TemplateVersionCompareResponse,
  TemplateVersionCreatePayload,
  TemplateVersionDeprecatePayload,
  TemplateVersionDetail,
  TemplateVersionPublishPayload,
  TemplateVersionStatus,
  TemplateVersionSummary,
  TemplateVersionUpdatePayload,
} from '../types';

// ---------------------------------------------------------------------------
// 1-6. Template Catalog
// ---------------------------------------------------------------------------

export const createDeviceTemplate = async (
  payload: DeviceTemplateCreatePayload
): Promise<DeviceTemplateDetail> => {
  const res = await api.post<DeviceTemplateDetail>('/device-templates', payload);
  return res.data;
};

export const listDeviceTemplates = async (
  params: DeviceTemplateListParams = {}
): Promise<DeviceTemplateListResponse> => {
  const res = await api.get<DeviceTemplateListResponse>('/device-templates', {
    params: {
      project_id: params.project_id || undefined,
      search: params.search?.trim() || undefined,
      status: params.status || undefined,
      device_category: params.device_category || undefined,
      protocol: params.protocol || undefined,
      page: params.page ?? 1,
      page_size: params.page_size ?? 20,
    },
  });
  return res.data;
};

export const getDeviceTemplate = async (templateId: string): Promise<DeviceTemplateDetail> => {
  const res = await api.get<DeviceTemplateDetail>(
    `/device-templates/${encodeURIComponent(templateId)}`
  );
  return res.data;
};

export const updateDeviceTemplate = async (
  templateId: string,
  payload: DeviceTemplateUpdatePayload
): Promise<DeviceTemplateDetail> => {
  const res = await api.patch<DeviceTemplateDetail>(
    `/device-templates/${encodeURIComponent(templateId)}`,
    payload
  );
  return res.data;
};

export const duplicateDeviceTemplate = async (
  templateId: string,
  payload: DeviceTemplateDuplicatePayload
): Promise<DeviceTemplateDetail> => {
  const res = await api.post<DeviceTemplateDetail>(
    `/device-templates/${encodeURIComponent(templateId)}/duplicate`,
    payload
  );
  return res.data;
};

export const archiveDeviceTemplate = async (
  templateId: string,
  payload: DeviceTemplateArchivePayload = {}
): Promise<DeviceTemplateDetail> => {
  const res = await api.post<DeviceTemplateDetail>(
    `/device-templates/${encodeURIComponent(templateId)}/archive`,
    payload
  );
  return res.data;
};

// ---------------------------------------------------------------------------
// 7-13. Template Versions
// ---------------------------------------------------------------------------

export const createTemplateVersion = async (
  templateId: string,
  payload: TemplateVersionCreatePayload
): Promise<TemplateVersionDetail> => {
  const res = await api.post<TemplateVersionDetail>(
    `/device-templates/${encodeURIComponent(templateId)}/versions`,
    payload
  );
  return res.data;
};

export const listTemplateVersions = async (
  templateId: string,
  status?: TemplateVersionStatus
): Promise<TemplateVersionSummary[]> => {
  const res = await api.get<TemplateVersionSummary[]>(
    `/device-templates/${encodeURIComponent(templateId)}/versions`,
    { params: { status: status || undefined } }
  );
  return res.data;
};

export const getTemplateVersion = async (versionId: string): Promise<TemplateVersionDetail> => {
  const res = await api.get<TemplateVersionDetail>(
    `/template-versions/${encodeURIComponent(versionId)}`
  );
  return res.data;
};

export const updateTemplateVersion = async (
  versionId: string,
  payload: TemplateVersionUpdatePayload
): Promise<TemplateVersionDetail> => {
  const res = await api.patch<TemplateVersionDetail>(
    `/template-versions/${encodeURIComponent(versionId)}`,
    payload
  );
  return res.data;
};

export const publishTemplateVersion = async (
  versionId: string,
  payload: TemplateVersionPublishPayload = {}
): Promise<TemplateVersionDetail> => {
  const res = await api.post<TemplateVersionDetail>(
    `/template-versions/${encodeURIComponent(versionId)}/publish`,
    payload
  );
  return res.data;
};

export const deprecateTemplateVersion = async (
  versionId: string,
  payload: TemplateVersionDeprecatePayload = {}
): Promise<TemplateVersionDetail> => {
  const res = await api.post<TemplateVersionDetail>(
    `/template-versions/${encodeURIComponent(versionId)}/deprecate`,
    payload
  );
  return res.data;
};

export const compareTemplateVersions = async (
  sourceVersionId: string,
  targetVersionId: string
): Promise<TemplateVersionCompareResponse> => {
  const res = await api.get<TemplateVersionCompareResponse>(
    `/template-versions/${encodeURIComponent(sourceVersionId)}/compare`,
    { params: { target_version_id: targetVersionId } }
  );
  return res.data;
};

// ---------------------------------------------------------------------------
// 14-17. Template Sensors
// ---------------------------------------------------------------------------

export const addTemplateSensor = async (
  versionId: string,
  payload: TemplateSensorCreatePayload
): Promise<TemplateSensor> => {
  const sanitized = buildTemplateSensorCreatePayload(payload);
  const res = await api.post<TemplateSensor>(
    `/template-versions/${encodeURIComponent(versionId)}/sensors`,
    sanitized
  );
  return res.data;
};

export const listTemplateSensors = async (versionId: string): Promise<TemplateSensor[]> => {
  const res = await api.get<TemplateSensor[]>(
    `/template-versions/${encodeURIComponent(versionId)}/sensors`
  );
  return res.data;
};

export const updateTemplateSensor = async (
  sensorId: string,
  payload: TemplateSensorUpdatePayload
): Promise<TemplateSensor> => {
  const sanitized = buildTemplateSensorUpdatePayload(payload);
  const res = await api.patch<TemplateSensor>(
    `/template-sensors/${encodeURIComponent(sensorId)}`,
    sanitized
  );
  return res.data;
};

export const deleteTemplateSensor = async (sensorId: string): Promise<void> => {
  await api.delete(`/template-sensors/${encodeURIComponent(sensorId)}`);
};

// ---------------------------------------------------------------------------
// 18-21. Device Preview & Assignments (reserved for Phase 5A.3.2-E UI)
// ---------------------------------------------------------------------------

export const previewDeviceTemplate = async (
  deviceId: string,
  payload: TemplatePreviewRequestPayload
): Promise<TemplatePreviewResponse> => {
  const res = await api.post<TemplatePreviewResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-preview`,
    payload
  );
  return res.data;
};

export const assignDeviceTemplate = async (
  deviceId: string,
  payload: TemplateAssignmentCreatePayload
): Promise<TemplateAssignmentResponse> => {
  const res = await api.post<TemplateAssignmentResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-assignment`,
    payload
  );
  return res.data;
};

export const getDeviceTemplateAssignment = async (
  deviceId: string
): Promise<TemplateAssignmentResponse | null> => {
  const res = await api.get<TemplateAssignmentResponse | null>(
    `/devices/${encodeURIComponent(deviceId)}/template-assignment`
  );
  return res.data;
};

export const getDeviceTemplateHistory = async (
  deviceId: string,
  page = 1,
  page_size = 20
): Promise<TemplateAssignmentHistoryResponse> => {
  const res = await api.get<TemplateAssignmentHistoryResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-history`,
    { params: { page, page_size } }
  );
  return res.data;
};

// ---------------------------------------------------------------------------
// 22-25. Phase 5A.3.2-E — Configuration Inheritance & Application
// ---------------------------------------------------------------------------

export const previewDeviceFromTemplate = async (
  payload: DeviceFromTemplatePreviewPayload
): Promise<TemplateInheritancePlanResponse> => {
  const res = await api.post<TemplateInheritancePlanResponse>(
    '/devices/from-template/preview',
    payload
  );
  return res.data;
};

export const createDeviceFromTemplate = async (
  payload: DeviceFromTemplateCreatePayload,
  idempotencyKey?: string
): Promise<TemplateApplyResultResponse> => {
  const res = await api.post<TemplateApplyResultResponse>(
    '/devices/from-template',
    payload,
    idempotencyKey ? { headers: { 'Idempotency-Key': idempotencyKey } } : undefined
  );
  return res.data;
};

export const previewExistingDeviceInheritance = async (
  deviceId: string,
  payload: { template_version_id: string; deployment?: Record<string, unknown> }
): Promise<TemplateInheritancePlanResponse> => {
  const res = await api.post<TemplateInheritancePlanResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-preview`,
    payload
  );
  return res.data;
};

export const applyDeviceTemplate = async (
  deviceId: string,
  payload: ExistingDeviceTemplateApplyPayload
): Promise<TemplateApplyResultResponse> => {
  const res = await api.post<TemplateApplyResultResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-apply`,
    payload
  );
  return res.data;
};

export const getDeviceTemplateConfiguration = async (
  deviceId: string
): Promise<DeviceTemplateConfigurationResponse> => {
  const res = await api.get<DeviceTemplateConfigurationResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-configuration`
  );
  return res.data;
};

// ---------------------------------------------------------------------------
// 26-31. Phase 5A.3.2-F — Version Upgrades, Snapshots & Controlled Rollback
// ---------------------------------------------------------------------------

export const getDeviceTemplateUpdates = async (
  deviceId: string
): Promise<DeviceTemplateUpdatesResponse> => {
  const res = await api.get<DeviceTemplateUpdatesResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-updates`
  );
  return res.data;
};

export const previewDeviceTemplateUpgrade = async (
  deviceId: string,
  payload: TemplateUpgradePreviewPayload
): Promise<TemplateUpgradePreviewResponse> => {
  const res = await api.post<TemplateUpgradePreviewResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-upgrade/preview`,
    payload
  );
  return res.data;
};

export const applyDeviceTemplateUpgrade = async (
  deviceId: string,
  payload: TemplateUpgradeApplyPayload
): Promise<TemplateUpgradeResultResponse> => {
  const res = await api.post<TemplateUpgradeResultResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-upgrade`,
    payload
  );
  return res.data;
};

export const previewDeviceTemplateRollback = async (
  deviceId: string,
  payload: TemplateRollbackPreviewPayload = {}
): Promise<TemplateRollbackPreviewResponse> => {
  const res = await api.post<TemplateRollbackPreviewResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-rollback/preview`,
    payload
  );
  return res.data;
};

export const applyDeviceTemplateRollback = async (
  deviceId: string,
  payload: TemplateRollbackApplyPayload
): Promise<TemplateRollbackResultResponse> => {
  const res = await api.post<TemplateRollbackResultResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-rollback`,
    payload
  );
  return res.data;
};

export const listDeviceTemplateSnapshots = async (
  deviceId: string,
  page = 1,
  page_size = 20,
  snapshot_type?: SnapshotType
): Promise<TemplateSnapshotListResponse> => {
  const res = await api.get<TemplateSnapshotListResponse>(
    `/devices/${encodeURIComponent(deviceId)}/template-snapshots`,
    { params: { page, page_size, snapshot_type: snapshot_type || undefined } }
  );
  return res.data;
};
