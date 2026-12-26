import api from '../../../services/api/axios';
import type {
  DeviceEnrollmentRecord,
  EnrollmentListParams,
  EnrollmentToken,
  EnrollmentTokenCreatePayload,
  EnrollmentTokenCreated,
  EnrollmentTokenListParams,
} from '../types';

export const listEnrollmentTokens = async (
  params: EnrollmentTokenListParams = {}
): Promise<EnrollmentToken[]> => {
  const response = await api.get<EnrollmentToken[]>('/enrollment/tokens', {
    params: {
      project_id: params.project_id || undefined,
      gateway_id: params.gateway_id || undefined,
      include_revoked: params.include_revoked,
      include_expired: params.include_expired,
    },
  });
  return response.data;
};

export const createEnrollmentToken = async (
  payload: EnrollmentTokenCreatePayload
): Promise<EnrollmentTokenCreated> => {
  // Never log payload responses because `enrollment_token` is a one-time plaintext secret.
  const response = await api.post<EnrollmentTokenCreated>('/enrollment/tokens', payload);
  return response.data;
};

export const revokeEnrollmentToken = async (tokenRecordId: string): Promise<void> => {
  await api.delete(`/enrollment/tokens/${encodeURIComponent(tokenRecordId)}`);
};

export const listDeviceEnrollments = async (
  params: EnrollmentListParams = {}
): Promise<DeviceEnrollmentRecord[]> => {
  const response = await api.get<DeviceEnrollmentRecord[]>('/enrollment/enrollments', {
    params: {
      project_id: params.project_id || undefined,
      gateway_id: params.gateway_id || undefined,
      status: params.status || undefined,
    },
  });
  return response.data;
};
