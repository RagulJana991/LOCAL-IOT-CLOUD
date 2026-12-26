export type EnrollmentTokenStatus = 'ACTIVE' | 'EXPIRED' | 'EXHAUSTED' | 'REVOKED';

export type EnrollmentRecordStatus =
  | 'PENDING'
  | 'PROVISIONING'
  | 'PROVISIONED'
  | 'ACTIVE'
  | 'FAILED'
  | 'SUSPENDED'
  | 'REVOKED';

export interface EnrollmentToken {
  id: string;
  token_id: string;
  name: string;
  project_id: string;
  gateway_id: string;
  template_id: string | null;
  expires_at: string;
  max_uses: number;
  used_count: number;
  revoked_at: string | null;
  created_by: string | null;
  is_active: boolean;
  status: EnrollmentTokenStatus;
  created_at: string;
  updated_at: string;
}

/**
 * Returned ONCE by POST /api/v1/enrollment/tokens.
 * NEVER persist `enrollment_token` in browser storage, logs, or query caches.
 */
export interface EnrollmentTokenCreated extends EnrollmentToken {
  enrollment_token: string;
}

/**
 * Creation payload for Phase 5A.3.2-A.
 * Intentionally excludes `template_id` until template APIs exist.
 */
export interface EnrollmentTokenCreatePayload {
  project_id: string;
  gateway_id: string;
  name: string;
  expires_at?: string;
  expires_in_hours?: number;
  max_uses: number;
}

export interface EnrollmentTokenListParams {
  project_id?: string;
  gateway_id?: string;
  include_revoked?: boolean;
  include_expired?: boolean;
}

export interface DeviceEnrollmentRecord {
  id: string;
  enrollment_token_id: string | null;
  project_id: string;
  gateway_id: string;
  device_id: string | null;
  external_device_id: string;
  device_name: string;
  model: string | null;
  firmware_version: string | null;
  connectivity_protocol: string;
  capabilities: string[];
  template_id: string | null;
  status: EnrollmentRecordStatus;
  attempt_count: number;
  last_error: string | null;
  source_ip: string | null;
  last_attempt_at: string | null;
  enrolled_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface EnrollmentListParams {
  project_id?: string;
  gateway_id?: string;
  status?: string;
}

export interface ResolvedProjectInfo {
  id: string;
  name: string;
  code: string;
  tenant_id: string;
  tenant_name: string;
  organization_id: string;
  organization_name: string;
}

export interface ResolvedGatewayInfo {
  id: string;
  name: string;
  code: string;
  protocol: string;
  project_id: string;
  project_name: string;
  tenant_id: string;
  tenant_name: string;
  organization_id: string;
  organization_name: string;
}

export interface EnrollmentHierarchyLookup {
  organizations: Array<{ id: string; name: string; code: string }>;
  tenants: Array<{ id: string; name: string; code: string; organization_id: string }>;
  projects: ResolvedProjectInfo[];
  gateways: ResolvedGatewayInfo[];
  projectsById: Record<string, ResolvedProjectInfo>;
  gatewaysById: Record<string, ResolvedGatewayInfo>;
}
