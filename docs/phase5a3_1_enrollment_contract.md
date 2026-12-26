# Phase 5A.3.1 — Device Identity & Enrollment Contract (PC1)

This document defines the PC1 (`LocalIoTCloud Server`) enrollment API and PC2 (`Virtual Edge Simulator`) registration contract implemented in Phase 5A.3.1.

## 1. Database Additions

- Migration: `20261224_5a3_1_enr` (revises `20261218_phase5_mb`)
- `devices` (additive nullable columns, existing devices remain untouched):
  - `external_device_id` (`VARCHAR(100)`, nullable, unique per `gateway_id`)
  - `enrollment_status` (`VARCHAR(30)`, nullable; separate from `status` and northbound/southbound runtime states)
- `device_enrollment_tokens`:
  - Stores `token_id` (public lookup ID) and `token_hash` (domain-separated HMAC-SHA256 digest only — plaintext tokens are never persisted)
  - Scoped to `project_id`, `gateway_id`, optional `template_id` (FK added in Phase 5A.3.2)
  - Tracks `expires_at`, `max_uses`, `used_count`, `revoked_at`, `created_by`
- `device_enrollments`:
  - Tracks enrollment attempts, `idempotency_key`, persistent `external_device_id`, device identity metadata, `status`, `attempt_count`, `source_ip`, `last_attempt_at`, and `enrolled_at`
  - Unique per `(gateway_id, external_device_id)`

## 2. Admin Endpoints (Admin JWT: `Super Admin` or `Org Admin`)

- `POST /api/v1/enrollment/tokens` — Issue a scoped enrollment token (plaintext `liot_enr_<token_id>.<secret>` returned once).
- `GET /api/v1/enrollment/tokens` — List tokens within caller's org/tenant scope (`ACTIVE | EXPIRED | EXHAUSTED | REVOKED`; never exposes hashes/secrets).
- `DELETE /api/v1/enrollment/tokens/{id}` — Revoke an enrollment token (`204 No Content`).
- `GET /api/v1/enrollment/enrollments` — List enrollment records within caller's org/tenant scope.

## 3. Device Registration Endpoint (Enrollment Token Header)

- `POST /api/v1/enrollment/register`
- Required header: `Authorization: Bearer liot_enr_<token_id>.<secret>` (over HTTPS).
- Optional header: `Idempotency-Key: <string>` (max 128 chars).
- Tokens in URL query parameters return `400 Bad Request`; unexpected body fields (including `token` / `enrollment_token`) return `422 Unprocessable Entity`.
- Example request body:
  ```json
  {
    "external_device_id": "VES-3DP-002",
    "device_name": "Virtual 3D Printer 02",
    "model": "Virtual-3DP",
    "firmware_version": "1.0.0",
    "connectivity_protocol": "MODBUS_TCP",
    "capabilities": ["TELEMETRY", "HEARTBEAT"]
  }
  ```
- Optional assertions: `tenant_id`, `project_id`, `gateway_id`. If provided and mismatched against the token's authorized scope, returns `403 Forbidden`.
- Responses:
  - `201 Created`: new device created (`status: "PENDING"`, `Device.status: "INACTIVE"` awaiting Phase 5A.3.3 credential provisioning).
  - `200 OK`: idempotent replay (`idempotent_replay: true`; never creates a duplicate device, never increments `used_count`, never exposes secrets).
  - `401 Unauthorized`: missing, malformed, unknown, expired, or revoked token.
  - `403 Forbidden`: exhausted token, inactive hierarchy, or tenant/project/gateway scope mismatch.
  - `409 Conflict`: `Idempotency-Key` reused for a different `external_device_id`.

## 4. Audit Events

All operations emit structured records in `audit_logs` (module `Enrollment`, zero plaintext secrets):
- `ENROLLMENT_TOKEN_CREATED`
- `ENROLLMENT_TOKEN_REVOKED`
- `DEVICE_ENROLLED`
- `DEVICE_ENROLLMENT_REPLAY`
- `DEVICE_ENROLLMENT_DENIED`
