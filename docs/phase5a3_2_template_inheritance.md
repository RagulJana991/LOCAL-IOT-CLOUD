# Phase 5A.3.2-E — Automatic Sensor and Protocol Configuration Inheritance

This document defines the architecture, database migration, REST API contracts, conflict detection policy, transaction/idempotency guarantees, UI workflows, deployment steps, and live acceptance test procedure for **LocalIoTCloud Phase 5A.3.2-E**.

- **Additive Alembic Revision**: `20261227_5a3_2e_inh`
- **Parent Revision**: `20261226_5a3_2_tpl` (unmodified)
- **Live Reference Entities** (never auto-modified during development/testing):
  - Template: `TPL-3DP-001` (`v1.0.0`, `MODBUS_TCP`, `PUBLISHED`, 4 sensors)
  - Device: `VES-3DP-002` (`PENDING`, `INACTIVE`)

---

## 1. Architecture & Inheritance Policy

A single server-side engine (`TemplateInheritanceEngine` in `app/modules/device_templates/services/inheritance_engine.py`) powers both:
1. **New device creation** from a published template version (`POST /devices/from-template`).
2. **Existing device configuration application** (`POST /devices/{device_id}/template-apply`).

Key invariants:
- Authoritative resolution: sensor definitions, protocol defaults, and capabilities are always loaded from the server database — never trusted from client payloads.
- Non-destructive default policy: existing custom sensors, existing credentials, `last_reading_at`, historical telemetry, `enrollment_status`, and `status` are never deleted or overwritten.
- Explicit separation between:
  - **Template assigned** (`device_template_assignments.status = 'ACTIVE'`)
  - **Configuration instantiated in PC1 DB** (`application_status = 'APPLIED'`, `configuration_applied = true`)
  - **Runtime configuration synchronized to PC2** (`runtime_synchronized = false` — deferred)
  - **Credentials provisioned** (derived from active `DeviceCredential` count; never auto-issued)
- **Device-specific deployment properties stay separate**: `host`/`ip_address`, `port`, actual Modbus `unit_id`, `serial_port`, `endpoint_url`, `serial_number`, `mac_address`, gateway identity, and credentials.
- For `MODBUS_TCP`, the template compatibility default `unit_id=1` is **never** silently assumed as the real equipment address. Callers must provide `deployment.unit_id` (or the device must already have one configured).
- Version upgrades between different **applied** template versions are blocked (`ACTIVE_APPLIED_VERSION_EXISTS`) and reserved for Phase F.

---

## 2. Additive Database Migration (`20261227_5a3_2e_inh`)

### Justification
The Phase B schema (`20261226_5a3_2_tpl`) could not distinguish metadata-only assignments from instantiated configurations or track sensor provenance.

### Added Columns
On `device_template_assignments`:
- `application_status VARCHAR(30) NOT NULL DEFAULT 'ASSIGNED_ONLY'` (`ASSIGNED_ONLY | APPLIED | PARTIAL | FAILED`)
- `applied_at DATETIME NULL` (UTC)
- `applied_by CHAR(36) NULL` FK → `users.id` (`ON DELETE SET NULL`)
- `configuration_fingerprint VARCHAR(64) NULL` (SHA-256 hex)
- `applied_summary_json TEXT NULL`
- `idempotency_key VARCHAR(128) NULL UNIQUE`

On `sensors`:
- `source VARCHAR(20) NOT NULL DEFAULT 'MANUAL'` (`MANUAL | TEMPLATE | ENROLLMENT`)
- `template_version_id CHAR(36) NULL` FK → `device_template_versions.id` (`ON DELETE SET NULL`)
- `template_sensor_id CHAR(36) NULL` FK → `device_template_sensors.id` (`ON DELETE SET NULL`)

All existing rows retain safe defaults (`ASSIGNED_ONLY` and `MANUAL`). No deployed migrations were modified, and this migration has **not** been applied to the live database.

---

## 3. REST API Operations (`/api/v1`)

Static routes (`/devices/from-template*`) are registered ahead of dynamic `/devices/{device_id}/...` routes.

| Method | Path | Success | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/devices/from-template/preview` | `200` | Read-only preview of new device creation (`mutated: false`, `configuration_fingerprint`) |
| `POST` | `/api/v1/devices/from-template` | `201` / `200` | Atomically create `INACTIVE/PENDING` device + inherit sensors/protocol/capabilities (supports `Idempotency-Key` header; no auto-credentials) |
| `POST` | `/api/v1/devices/{device_id}/template-preview` | `200` | Extended backward-compatible preview with inheritance plan, conflicts, and fingerprint |
| `POST` | `/api/v1/devices/{device_id}/template-apply` | `200` | Atomically apply published version (requires `expected_fingerprint`; idempotent replay supported; promotes metadata-only assignment) |
| `GET` | `/api/v1/devices/{device_id}/template-configuration` | `200` | Current application state, inherited vs custom sensors, protocol config, capabilities, and credential state |
| `GET` | `/api/v1/devices/{device_id}/template-history` | `200` | Paginated history now including `application_status`, `applied_at`, `configuration_applied`, `runtime_synchronized` |

---

## 4. Conflict Classifications & Codes

Classifications: `CREATE`, `UNCHANGED`, `PRESERVE`, `REVIEW`, `CONFLICT`, `BLOCKED`.

Blocking conflicts (`can_apply: false`, HTTP `409` on apply):
- `CROSS_PROJECT_ASSIGNMENT`
- `TEMPLATE_ARCHIVED`
- `VERSION_NOT_PUBLISHED`
- `PROTOCOL_MISMATCH`
- `GATEWAY_UPLINK_INCOMPATIBLE` / `GATEWAY_UPLINK_UNSUPPORTED`
- `ACTIVE_APPLIED_VERSION_EXISTS` (reserved for Phase F)
- `DEVICE_CODE_TAKEN`
- `MISSING_MODBUS_HOST` / `MISSING_MODBUS_UNIT_ID` / `MISSING_SERIAL_PORT` / `MISSING_OPCUA_ENDPOINT`
- `SENSOR_DATA_TYPE_MISMATCH` / `SENSOR_REGISTER_MISMATCH`
- `INVALID_REGISTER_MAPPING` / `REGISTER_OVERLAP`

Non-blocking review warnings (`PRESERVE` / `REVIEW`):
- `SENSOR_UNIT_MISMATCH`
- `SENSOR_CALIBRATION_DIFF`
- `SENSOR_MISSING_REGISTER_MAPPING`
- Privileged capability notices (`REMOTE_COMMANDS`, `FACTORY_RESET`, etc. never grant command authorization automatically).

---

## 5. Transaction Protection, Stale Previews & Idempotency

- **Single transaction**: device creation (when new) + sensor creation + protocol defaults + capability merge + assignment upsert/promotion + 5 audit log events commit together or roll back cleanly on any failure.
- **Row locking**: locks target `Device`, `DeviceTemplateVersion`, `DeviceTemplate`, and active `DeviceTemplateAssignment` on MySQL/PostgreSQL/MariaDB.
- **Stale preview detection**: preview returns a deterministic SHA-256 `configuration_fingerprint`. `POST /template-apply` requires `expected_fingerprint` and rejects mismatches with `409 Conflict`.
- **Idempotency**:
  - `POST /devices/from-template` accepts `Idempotency-Key` header (replays return `200 OK` with `idempotent_replay: true`; mismatched identity returns `409 Conflict`).
  - `POST /devices/{device_id}/template-apply` on an already-`APPLIED` same version with zero pending creates returns `200 OK` with `idempotent_replay: true`.
- **Licensing**: `POST /devices/from-template` validates `LicenseFeature.DEVICES` capacity before inserting.

---

## 6. Audit Events (`module="DeviceTemplates"`)

- `DEVICE_CREATED_FROM_TEMPLATE`
- `TEMPLATE_CONFIGURATION_APPLIED`
- `TEMPLATE_SENSORS_INSTANTIATED`
- `TEMPLATE_PROTOCOL_DEFAULTS_APPLIED`
- `TEMPLATE_CAPABILITIES_APPLIED`

All audit records are written transactionally and defensively sanitized against secret keys.

---

## 7. Frontend Components & Workflows

- **Create Device (`DeviceList.tsx`)**: Adds `From Template` button and `Configure Manually` vs `Create From Template` method selector (`DeviceCreationMethodSelector.tsx` + `TemplateDeviceWizard.tsx`). Existing manual creation flow is preserved.
- **Device Details (`DeviceDetails.tsx`)**: Adds **Template** tab (`DeviceTemplateTab.tsx`) with `TemplateApplicationStatus.tsx`, inherited vs preserved custom sensor tables (`InheritedSensorTable.tsx`), assignment history, and `AssignTemplateDialog.tsx` → `TemplateConfigurationPreview.tsx` (`InheritanceConflictPanel.tsx`, `ConfigurationDiffTable.tsx`, `RegisterAllocationView.tsx`) → `TemplateApplicationDialog.tsx`.
- Operators have read-only access; Viewers are denied; admins see assignment/apply controls.

---

## 8. Deployment Instructions (When Ready — Not Executed)

```bash
# 1. Backup MySQL first (recommended before additive migration)
# 2. Run additive migration
docker compose exec backend alembic upgrade 20261227_5a3_2e_inh
docker compose exec backend alembic current

# 3. Rebuild & restart backend and frontend containers
docker compose build backend frontend
docker compose up -d --no-deps backend frontend

# 4. Verify readiness
curl -sf http://localhost:8000/readyz
```

---

## 9. Live Acceptance Test Procedure (Manual, Operator-Initiated)

1. Confirm `alembic current` shows `20261227_5a3_2e_inh (head)` and `/readyz` is healthy.
2. Open **Device Details** for `VES-3DP-002` → **Template** tab.
   - Verify it shows `PENDING`, `INACTIVE`, `runtime_synchronized: false`, and no template applied yet.
3. Click **Assign Template**, select `TPL-3DP-001` (`v1.0.0`, `PUBLISHED`), enter the actual lab equipment IP/host and explicit `unit_id`, and click **Preview Changes**.
   - Verify 4 sensors are classified `CREATE` (`NOZZLE_TEMP`, `BED_TEMP`, `POWER` `FLOAT32×2`, `PRINT_PROGRESS`), register allocation shows zero overlaps, and `mutated: false`.
4. Confirm **Apply Configuration** only when ready.
   - Verify `configuration_applied: true`, `runtime_synchronized: false`, `enrollment_status: PENDING`, `device_status: INACTIVE`, and credentials remain untouched.
5. Re-run preview/apply for the same version to confirm idempotency (`idempotent_replay: true`, zero duplicates).
6. Verify `GET /api/v1/devices/{ves_3dp_002_id}/industrial-profile` returns the 4 inherited register mappings with the explicit deployment `unit_id`.

---

## 10. Deferred Work

- Phase F: Controlled version upgrades, migrations, and rollback between different applied template versions.
- Phase G: Runtime configuration synchronization to PC2 / Mosquitto.
- Automatic credential issuance & enrollment-driven device activation.
