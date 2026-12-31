# Phase 5A.3.2-F — Template Version Upgrades, Snapshots & Controlled Rollback

This document describes the architecture, additive database migration, REST API contracts, safety invariants, frontend workflows, deployment steps, and live acceptance test procedure for **LocalIoTCloud Phase 5A.3.2-F**.

- **Additive Alembic Revision**: `20261229_5a3_2f_upg`
- **Parent Revision**: `20261227_5a3_2e_inh` (unmodified)
- **Live Test Plan**:
  - `VES-3DP-002` (Modbus port `503`): controlled upgrade (`v1.0.0` → `v1.1.0`, `4 → 6` active sensors) and rollback (`6 → 4` active sensors)
  - `VES-3DP-003` (Modbus port `504`): unchanged reference device (`v1.0.0`, `4` active sensors)
  - PC2, Mosquitto, and existing telemetry pipelines remain unchanged.

---

## 1. Architecture & Core Guarantees

`TemplateUpgradeEngine` (`backend/app/modules/device_templates/services/upgrade_engine.py`) handles:
1. **Update discovery** (`GET /devices/{id}/template-updates`)
2. **Version comparison & upgrade preview** (`POST /devices/{id}/template-upgrade/preview`) — zero DB writes (`mutated: false`)
3. **Immutable secret-free snapshots** (`device_template_snapshots` table, `GET /devices/{id}/template-snapshots`)
4. **Transactional upgrade execution** (`POST /devices/{id}/template-upgrade`)
5. **Controlled rollback preview & apply** (`POST /devices/{id}/template-rollback/preview`, `POST /devices/{id}/template-rollback`)

Safety invariants:
- Device-specific connection settings (`host`/`ip_address`, `port`, `unit_id`, `slave_id`, `serial_port`, `endpoint_url`, `uplink_protocol`) are always preserved.
- Credentials and raw secrets are never modified or stored in snapshots (`auth_summary` records only `active_key_count` and `secrets_captured: false`).
- Manual/custom sensors (`source != 'TEMPLATE'`) and historical telemetry (`last_reading_at`) are never deleted or overwritten.
- Removed or upgrade-introduced template sensors are safely deactivated (`is_active = false`, `status = 'INACTIVE'`) rather than deleted.
- Re-upgrading after a rollback reactivates existing sensor rows, preserving their UUIDs and historical telemetry links.
- Row locking (`FOR UPDATE` on MySQL/PostgreSQL), deterministic SHA-256 preview fingerprints (stale preview rejected with `409`), idempotent replay (`200 OK`, `idempotent_replay: true`), and atomic rollback on any failure.
- Active assignment superseding updates the old row to `SUPERSEDED` + `ended_at` and flushes before inserting the new `ACTIVE` row so `uq_template_assignment_active_device` is always satisfied.

---

## 2. Additive Migration (`20261229_5a3_2f_upg`)

Creates `device_template_snapshots`:
- `device_id` FK → `devices.id` (`ON DELETE RESTRICT`)
- `assignment_id` FK → `device_template_assignments.id` (`ON DELETE SET NULL`)
- `template_version_id` FK → `device_template_versions.id` (`ON DELETE RESTRICT`)
- `target_template_version_id` FK → `device_template_versions.id` (`ON DELETE SET NULL`)
- `snapshot_type` (`PRE_UPGRADE` | `PRE_ROLLBACK` | `MANUAL`)
- `snapshot_reason`, `snapshot_hash` (SHA-256 hex), `snapshot_json` (canonical secret-free JSON)
- `created_by`, `restored_at`, `restored_by`, `restored_count`

`hard_delete.py` deletes `DeviceTemplateSnapshot` before `DeviceTemplateAssignment` / `Device` and nullifies user references.

---

## 3. REST API Endpoints (`/api/v1`)

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/devices/{id}/template-updates` | Check newer published versions and rollback availability |
| `POST` | `/devices/{id}/template-upgrade/preview` | Read-only upgrade diff (`ADDED`, `UNCHANGED`, `MODIFIED`, `REMOVED`, `CONFLICT`, `CUSTOM`) + fingerprint |
| `POST` | `/devices/{id}/template-upgrade` | Atomic snapshot + upgrade (requires `expected_fingerprint`; idempotent replay supported) |
| `POST` | `/devices/{id}/template-rollback/preview` | Read-only rollback preview against a snapshot + fingerprint |
| `POST` | `/devices/{id}/template-rollback` | Atomic `PRE_ROLLBACK` snapshot + controlled rollback |
| `GET` | `/devices/{id}/template-snapshots` | Paginated configuration snapshot history |

---

## 4. Audit Events (`module="DeviceTemplates"`)

- `TEMPLATE_SNAPSHOT_CREATED`
- `TEMPLATE_UPGRADE_APPLIED`
- `TEMPLATE_ROLLBACK_APPLIED`
- `TEMPLATE_ASSIGNMENT_SUPERSEDED`
- `TEMPLATE_SENSORS_INSTANTIATED`
- `TEMPLATE_SENSOR_REACTIVATED`
- `DEVICE_SENSOR_UPDATED_BY_TEMPLATE`
- `TEMPLATE_SENSOR_DEACTIVATED`

---

## 5. Frontend Components (`frontend/src/features/device-templates/`)

- `DeviceTemplateTab.tsx` — adds **Check for Updates**, **Compare Versions / Upgrade**, **Rollback**, **Deactivated / Historical Sensors**, and **Configuration History**.
- `TemplateUpgradeDialog.tsx` — version selector, side-by-side comparison, preserved connection settings & credentials, register allocation check, conflict panel, and explicit approval gate.
- `TemplateRollbackDialog.tsx` — snapshot selector, rollback preview, preserved settings, and confirmation gate.
- `TemplateConfigurationHistory.tsx` — snapshots table + assignment history table (including `UPGRADE` / `ROLLBACK` sources).

---

## 6. Deployment & Live Validation (PC1 Only)

```bash
# 1. Backup MySQL first, then apply additive migration
docker compose exec backend alembic upgrade 20261229_5a3_2f_upg
docker compose exec backend alembic current

# 2. Rebuild & restart backend and frontend
docker compose build backend frontend
docker compose up -d --no-deps backend frontend

# 3. Verify readiness
curl -sf http://localhost:8000/readyz
```

Then validate manually in the UI on PC1:
1. Publish `v1.1.0` of the Industrial 3D Printer template (adding `MOTOR_CURRENT` @5 and `CHAMBER_TEMP` @6 — simulator support required before PC2 runtime use).
2. Open `VES-3DP-002` → **Template** tab → **Check for Updates** → **Preview Upgrade** (confirm `4 → 6` sensors, port `503` preserved, `mutated: false`).
3. Approve **Apply Upgrade** → verify `6` active sensors, `PRE_UPGRADE` snapshot recorded, `VES-3DP-003` untouched on `v1.0.0` (4 sensors, port `504`).
4. Click **Rollback** → **Preview Rollback** → **Confirm Rollback** → verify `6 → 4` active sensors, `2` deactivated sensors preserved, credentials & telemetry untouched.
