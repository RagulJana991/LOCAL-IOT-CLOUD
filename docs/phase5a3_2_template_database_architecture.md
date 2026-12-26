# Phase 5A.3.2-B — Reusable Device Template Database Architecture

This document describes the database foundation for reusable, version-controlled industrial IoT device templates on PC1 (`LocalIoTCloud Server`).

- **Alembic revision**: `20261226_5a3_2_tpl`
- **Parent revision**: `20261224_5a3_1_enr`
- **Target database**: MySQL 8.4 (InnoDB) — also verified on SQLite 3.50.4 for isolated tests
- **Scope**: Database models, constraints, relationships, hard-delete integration, and migration only. REST APIs, template services, UI pages, seeding, and automatic device assignment are deferred to Phase 5A.3.2-C+.

---

## 1. Entity Relationship Diagram

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ TENANTS : contains
    TENANTS ||--o{ PROJECTS : contains
    PROJECTS ||--o{ GATEWAYS : contains
    PROJECTS ||--o{ DEVICE_TEMPLATES : owns
    PROJECTS ||--o{ DEVICE_ENROLLMENT_TOKENS : scopes
    PROJECTS ||--o{ DEVICE_ENROLLMENTS : scopes
    GATEWAYS ||--o{ DEVICES : contains
    GATEWAYS ||--o{ DEVICE_ENROLLMENT_TOKENS : scopes
    GATEWAYS ||--o{ DEVICE_ENROLLMENTS : scopes
    USERS ||--o{ DEVICE_TEMPLATES : created_by
    USERS ||--o{ DEVICE_TEMPLATE_VERSIONS : published_by
    USERS ||--o{ DEVICE_TEMPLATE_ASSIGNMENTS : assigned_by
    DEVICE_TEMPLATES ||--o{ DEVICE_TEMPLATE_VERSIONS : versions
    DEVICE_TEMPLATE_VERSIONS ||--o{ DEVICE_TEMPLATE_SENSORS : defines
    DEVICE_TEMPLATE_VERSIONS ||--o{ DEVICE_TEMPLATE_ASSIGNMENTS : pinned_by
    DEVICES ||--o{ DEVICE_TEMPLATE_ASSIGNMENTS : assigned_history
    DEVICE_TEMPLATES ||--o{ DEVICE_ENROLLMENT_TOKENS : optional_template
    DEVICE_TEMPLATE_VERSIONS ||--o{ DEVICE_ENROLLMENT_TOKENS : optional_version
    DEVICE_TEMPLATES ||--o{ DEVICE_ENROLLMENTS : optional_template
    DEVICE_TEMPLATE_VERSIONS ||--o{ DEVICE_ENROLLMENTS : optional_version
```

---

## 2. Database Schema Definitions

All tables inherit standard `BaseModel` audit fields:
- `id` (`CHAR(36)`, PK, UUID v4 string)
- `created_at` (`DATETIME`, `NOT NULL`, `DEFAULT CURRENT_TIMESTAMP`, UTC)
- `updated_at` (`DATETIME`, `NOT NULL`, `DEFAULT CURRENT_TIMESTAMP`, UTC, updated on change via ORM `onupdate=func.now()`)
- `is_active` (`BOOLEAN`, `NOT NULL`, `DEFAULT 1`)

### 2.1 `device_templates`

Project-scoped blueprint catalog entries.

| Column | Type | Nullable | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | `CHAR(36)` | NO | UUID | Primary key (`pk_device_templates`) |
| `project_id` | `CHAR(36)` | NO | — | FK → `projects.id` (`ON DELETE RESTRICT`) |
| `code` | `VARCHAR(64)` | NO | — | Unique per `project_id` |
| `name` | `VARCHAR(150)` | NO | — | Indexed |
| `description` | `TEXT` | YES | `NULL` | Human-readable summary |
| `device_category` | `VARCHAR(30)` | NO | `'UNCLASSIFIED'` | `VIRTUAL \| EMBEDDED \| LINUX \| INDUSTRIAL \| UNCLASSIFIED` |
| `manufacturer` | `VARCHAR(100)` | YES | `NULL` | Optional equipment vendor |
| `model` | `VARCHAR(100)` | YES | `NULL` | Optional hardware/equipment model |
| `status` | `VARCHAR(20)` | NO | `'ACTIVE'` | `ACTIVE \| INACTIVE \| DEPRECATED \| ARCHIVED` |
| `created_by` | `CHAR(36)` | YES | `NULL` | FK → `users.id` (`ON DELETE SET NULL`) |
| `created_at` | `DATETIME` | NO | `CURRENT_TIMESTAMP` | UTC |
| `updated_at` | `DATETIME` | NO | `CURRENT_TIMESTAMP` | UTC |
| `is_active` | `BOOLEAN` | NO | `1` | Soft-delete flag |

**Constraints & Indexes**:
- `pk_device_templates` (`id`)
- `uq_device_template_project_code` (`project_id`, `code`)
- `uq_device_template_id_project` (`id`, `project_id`) — supports composite FKs from enrollment tables
- `ck_device_templates_status`, `ck_device_templates_category`
- Indexes: `ix_device_templates_project_id`, `ix_device_templates_name`, `ix_device_templates_device_category`, `ix_device_templates_status`, `ix_device_templates_created_by`, `ix_device_templates_project_status`

### 2.2 `device_template_versions`

Immutable-when-published configuration snapshots belonging to a `device_templates` row.

| Column | Type | Nullable | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | `CHAR(36)` | NO | UUID | Primary key (`pk_device_template_versions`) |
| `template_id` | `CHAR(36)` | NO | — | FK → `device_templates.id` (`ON DELETE RESTRICT`) |
| `version_number` | `INTEGER` | NO | — | Monotonic integer (`>= 1`), unique per template |
| `version_label` | `VARCHAR(50)` | NO | — | Semantic/display label (e.g. `1.0.0`), unique per template |
| `connectivity_protocol` | `VARCHAR(30)` | NO | — | `MQTT \| HTTP \| COAP \| WEBSOCKET \| MODBUS_TCP \| MODBUS_RTU \| OPC_UA` |
| `gateway_transport_protocol` | `VARCHAR(30)` | YES | `NULL` | Optional uplink: `MQTT \| HTTP \| COAP \| WEBSOCKET` |
| `management_method` | `VARCHAR(30)` | NO | `'MANUAL'` | `VES_MANAGED \| SSH_MANAGED \| GATEWAY_MANAGED \| EXTERNALLY_MANAGED \| MANUAL` |
| `protocol_config_json` | `TEXT` | YES | `NULL` | Reusable defaults only (no hosts/IPs/secrets) |
| `capabilities_json` | `TEXT` | YES | `NULL` | JSON array of reusable capability identifiers/objects |
| `metadata_schema_json` | `TEXT` | YES | `NULL` | Optional JSON Schema for deployment metadata |
| `status` | `VARCHAR(20)` | NO | `'DRAFT'` | `DRAFT \| PUBLISHED \| DEPRECATED` |
| `published_at` | `DATETIME` | YES | `NULL` | UTC timestamp when published |
| `published_by` | `CHAR(36)` | YES | `NULL` | FK → `users.id` (`ON DELETE SET NULL`) |
| `change_notes` | `TEXT` | YES | `NULL` | Release notes for this revision |
| `created_at` | `DATETIME` | NO | `CURRENT_TIMESTAMP` | UTC |
| `updated_at` | `DATETIME` | NO | `CURRENT_TIMESTAMP` | UTC |
| `is_active` | `BOOLEAN` | NO | `1` | Soft-delete flag |

**Constraints & Indexes**:
- `pk_device_template_versions` (`id`)
- `uq_template_version_template_number` (`template_id`, `version_number`)
- `uq_template_version_template_label` (`template_id`, `version_label`)
- `uq_template_version_id_template` (`id`, `template_id`) — supports composite FKs ensuring version belongs to template
- `ck_template_versions_number_positive`, `ck_template_versions_status`, `ck_template_versions_connectivity_protocol`, `ck_template_versions_gateway_transport`, `ck_template_versions_management_method`
- Indexes: `ix_device_template_versions_template_id`, `ix_device_template_versions_connectivity_protocol`, `ix_device_template_versions_status`, `ix_device_template_versions_published_by`, `ix_template_versions_template_status`

### 2.3 `device_template_sensors`

Sensor definitions attached to a specific `device_template_versions` row. Mirrors `sensors` column conventions and reuses `ModbusRegisterMapping` JSON schema from `app.modules.sensors.schemas.sensor`.

| Column | Type | Nullable | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | `CHAR(36)` | NO | UUID | Primary key (`pk_device_template_sensors`) |
| `template_version_id` | `CHAR(36)` | NO | — | FK → `device_template_versions.id` (`ON DELETE CASCADE`) |
| `code` | `VARCHAR(20)` | NO | — | Unique per `template_version_id` (matches `sensors.code`) |
| `name` | `VARCHAR(150)` | NO | — | Indexed |
| `sensor_type` | `VARCHAR(50)` | NO | `'CUSTOM'` | e.g. `TEMPERATURE`, `POWER`, `CUSTOM` |
| `unit` | `VARCHAR(20)` | YES | `NULL` | Measurement unit symbol |
| `data_type` | `VARCHAR(20)` | NO | `'number'` | `number \| boolean \| string \| json \| geo` |
| `min_value` | `FLOAT` | YES | `NULL` | Optional lower bound |
| `max_value` | `FLOAT` | YES | `NULL` | Optional upper bound (`>= min_value`) |
| `default_value` | `VARCHAR(255)` | YES | `NULL` | Optional default value string |
| `sampling_interval` | `INTEGER` | YES | `5` | Seconds (`>= 1`) |
| `calibration_scale` | `FLOAT` | NO | `1.0` | Non-zero multiplier (`!= 0`) |
| `calibration_offset` | `FLOAT` | NO | `0.0` | Additive offset |
| `register_mapping_json` | `TEXT` | YES | `NULL` | Compatible with `ModbusRegisterMapping` |
| `is_required` | `BOOLEAN` | NO | `1` | Whether sensor is required on device instantiation |
| `display_order` | `INTEGER` | NO | `0` | Non-negative UI ordering (`>= 0`) |
| `created_at` | `DATETIME` | NO | `CURRENT_TIMESTAMP` | UTC |
| `updated_at` | `DATETIME` | NO | `CURRENT_TIMESTAMP` | UTC |
| `is_active` | `BOOLEAN` | NO | `1` | Soft-delete flag |

**Constraints & Indexes**:
- `pk_device_template_sensors` (`id`)
- `uq_template_sensor_version_code` (`template_version_id`, `code`)
- `ck_template_sensors_min_max` (`min_value IS NULL OR max_value IS NULL OR min_value <= max_value`)
- `ck_template_sensors_sampling_interval_positive` (`sampling_interval IS NULL OR sampling_interval >= 1`)
- `ck_template_sensors_calibration_scale_nonzero` (`calibration_scale != 0`)
- `ck_template_sensors_display_order_nonneg` (`display_order >= 0`)
- `ck_template_sensors_data_type`
- Indexes: `ix_device_template_sensors_template_version_id`, `ix_device_template_sensors_name`, `ix_template_sensors_version_order`

### 2.4 `device_template_assignments`

Version-pinned assignment history linking devices to template versions.

| Column | Type | Nullable | Default | Notes |
| --- | --- | --- | --- | --- |
| `id` | `CHAR(36)` | NO | UUID | Primary key (`pk_device_template_assignments`) |
| `device_id` | `CHAR(36)` | NO | — | FK → `devices.id` (`ON DELETE RESTRICT`) |
| `template_version_id` | `CHAR(36)` | NO | — | FK → `device_template_versions.id` (`ON DELETE RESTRICT`) |
| `assigned_by` | `CHAR(36)` | YES | `NULL` | FK → `users.id` (`ON DELETE SET NULL`) |
| `assigned_at` | `DATETIME` | NO | `CURRENT_TIMESTAMP` | UTC |
| `assignment_source` | `VARCHAR(20)` | NO | `'MANUAL'` | `MANUAL \| ENROLLMENT \| UPGRADE \| ROLLBACK` |
| `status` | `VARCHAR(20)` | NO | `'ACTIVE'` | `ACTIVE \| SUPERSEDED \| REMOVED` |
| `ended_at` | `DATETIME` | YES | `NULL` | UTC; must be `NULL` while `status = 'ACTIVE'` |
| `active_device_id` | `CHAR(36)` | YES | GENERATED STORED | `CASE WHEN status = 'ACTIVE' THEN device_id ELSE NULL END` |
| `created_at` | `DATETIME` | NO | `CURRENT_TIMESTAMP` | UTC |
| `updated_at` | `DATETIME` | NO | `CURRENT_TIMESTAMP` | UTC |
| `is_active` | `BOOLEAN` | NO | `1` | Soft-delete flag |

**Single ACTIVE Assignment Invariant (MySQL 8.4 + SQLite 3.31+ compatible)**:
- `active_device_id` is a `STORED` generated column returning `device_id` only when `status = 'ACTIVE'`, and `NULL` otherwise.
- `uq_template_assignment_active_device` enforces `UNIQUE (active_device_id)`.
- Because SQL, MySQL InnoDB, and SQLite permit multiple `NULL` entries in a `UNIQUE` index, each device may have **at most one `ACTIVE` assignment** while retaining **unlimited `SUPERSEDED` and `REMOVED` historical rows**.
- `device_id` uses `ON DELETE RESTRICT` because MySQL 8.4 disallows `CASCADE` or `SET NULL` FK actions on base columns referenced by a `STORED` generated column. Bottom-up removal is handled explicitly in `app.shared.services.hard_delete`.

**Other Constraints & Indexes**:
- `ck_template_assignments_source`, `ck_template_assignments_status`, `ck_template_assignments_active_not_ended`
- Indexes: `ix_device_template_assignments_device_id`, `ix_device_template_assignments_template_version_id`, `ix_device_template_assignments_assigned_by`, `ix_device_template_assignments_status`, `ix_template_assignments_device_status`, `ix_template_assignments_version_status`

---

## 3. Enrollment Table Integration

Both `device_enrollment_tokens` and `device_enrollments` keep their existing nullable `template_id` columns and gain a nullable `template_version_id CHAR(36)` column for future version-pinned enrollment.

Added constraints on **both** tables:
- **Same-project template FK**:
  - `fk_enrollment_tokens_template_project`: `(template_id, project_id) → device_templates (id, project_id) ON DELETE RESTRICT`
  - `fk_enrollments_template_project`: `(template_id, project_id) → device_templates (id, project_id) ON DELETE RESTRICT`
- **Version-belongs-to-template FK**:
  - `fk_enrollment_tokens_version_template`: `(template_version_id, template_id) → device_template_versions (id, template_id) ON DELETE RESTRICT`
  - `fk_enrollments_version_template`: `(template_version_id, template_id) → device_template_versions (id, template_id) ON DELETE RESTRICT`
- **No version without template**:
  - `ck_enrollment_tokens_version_requires_template`: `template_version_id IS NULL OR template_id IS NOT NULL`
  - `ck_enrollments_version_requires_template`: `template_version_id IS NULL OR template_id IS NOT NULL`
- **Supporting indexes**:
  - `device_enrollment_tokens`: `ix_device_enrollment_tokens_template_version_id`, `ix_enrollment_tokens_template_project`, `ix_enrollment_tokens_template_version`
  - `device_enrollments`: `ix_device_enrollments_template_id`, `ix_device_enrollments_template_version_id`, `ix_enrollments_template_project`, `ix_enrollments_template_version`

Behavior matrix for `(template_id, template_version_id)` (under `MATCH SIMPLE` semantics in MySQL 8.4 & SQLite):

| `template_id` | `template_version_id` | Result |
| --- | --- | --- |
| `NULL` | `NULL` | Allowed (backward-compatible template-less enrollment) |
| `T1` (same project) | `NULL` | Allowed (template-scoped, unpinned) |
| `T1` (same project) | `V1` (belongs to `T1`) | Allowed (template-scoped, version-pinned) |
| `T_other_project` | `NULL` or `V` | **Rejected** by composite FK |
| `T1` | `V_of_T2` | **Rejected** by composite FK |
| `NULL` | `V1` | **Rejected** by CHECK constraint |

---

## 4. Lifecycles

### Template Lifecycle (`device_templates.status`)
`ACTIVE` → `INACTIVE` / `DEPRECATED` → `ARCHIVED`

### Version Lifecycle (`device_template_versions.status`)
`DRAFT` → `PUBLISHED` → `DEPRECATED`

- Only `DRAFT` versions are editable (enforced in Phase C services).
- `PUBLISHED` and `DEPRECATED` versions are immutable snapshots; changes create a new `DRAFT` with incremented `version_number`.

### Assignment Lifecycle (`device_template_assignments.status`)
- Created as `ACTIVE` (`ended_at = NULL`, source in `MANUAL | ENROLLMENT | UPGRADE | ROLLBACK`).
- On upgrade/rollback: old `ACTIVE` row transitions to `SUPERSEDED` with `ended_at = utcnow()`, new row is inserted as `ACTIVE` within the same DB transaction.
- On removal: `ACTIVE` row transitions to `REMOVED` with `ended_at = utcnow()`.

---

## 5. Multi-Tenant Isolation & Referential Integrity

Hierarchy: `Organization → Tenant → Project → DeviceTemplate → DeviceTemplateVersion → DeviceTemplateSensor`

| Guarantee | Enforcement Layer |
| --- | --- |
| Unique template `code` per project | **Database** (`uq_device_template_project_code`) |
| Unique `version_number` / `version_label` per template | **Database** (`uq_template_version_template_number`, `uq_template_version_template_label`) |
| Unique sensor `code` per template version | **Database** (`uq_template_sensor_version_code`) |
| Sensor numeric ranges & non-zero scale | **Database** (`ck_template_sensors_*`) |
| At most one `ACTIVE` assignment per device | **Database** (`uq_template_assignment_active_device` on generated `active_device_id`) |
| Enrollment `template_id` belongs to same `project_id` | **Database** (`fk_*_template_project`) |
| Enrollment `template_version_id` belongs to `template_id` | **Database** (`fk_*_version_template` + `ck_*_version_requires_template`) |
| Prevent direct deletion of referenced templates/versions | **Database** (`ON DELETE RESTRICT`) |
| Assignment `device.gateway.project_id == version.template.project_id` | **Service layer (Phase C)** — intentionally avoids duplicating `project_id` on `device_template_assignments` |
| Published version & child sensor immutability | **Service layer (Phase C)** |
| Forbidden keys (secrets, IPs, serials, UUIDs) rejected in JSON | **Service layer / validators (Phase C)** |
| `published_at` required on `PUBLISHED` transitions | **Service layer (Phase C)** |
| `TenantGuard.device_template` / `device_template_version` scoping | **Service layer (Phase C)** |
| Only `PUBLISHED` versions assignable on new enrollments | **Service layer (Phase C)** |

---

## 6. Configuration Boundaries

**Allowed in templates**:
- Device classification (`device_category`, `manufacturer`, `model`)
- Equipment protocol (`connectivity_protocol`) & uplink protocol (`gateway_transport_protocol`)
- Management method (`management_method`)
- Sensor definitions, units, bounds, calibration factors, default polling intervals
- Reusable Modbus/OPC-UA register mappings (relative unit/FC/address/type/scale/offset)
- Capability declarations & metadata JSON schema

**NEVER stored in templates**:
- Device authentication secrets, API keys, MQTT passwords
- Enrollment tokens or enrollment secrets
- TLS private keys or passphrases
- Device-specific UUIDs
- Equipment IP addresses or hostnames (kept in `devices` / `gateways` / `device_protocol_configs`)
- Actual device serial numbers or MAC addresses
- Telemetry history

---

## 7. Timestamp Consistency

- All timestamp columns store **UTC** instants (`created_at`, `updated_at`, `published_at`, `assigned_at`, `ended_at`).
- Phase 5A.3.2-A frontend UTC parsing fixes remain untouched.
- Future Phase 5A.3.2-C API schemas **MUST** serialize all datetime fields with explicit UTC offset (`+00:00`) or trailing `Z` (e.g., `2026-12-26T08:30:00Z`).

---

## 8. Migration & Rollback Instructions

Before upgrading, the migration executes preflight SQL validation on `device_enrollment_tokens` and `device_enrollments`. If any row has an orphaned/cross-project `template_id` or a mismatched `template_version_id`, the migration **aborts with `RuntimeError`** without modifying or deleting any existing records.

```bash
# Verify current head (expected: 20261224_5a3_1_enr before upgrade)
alembic current

# Upgrade to Phase 5A.3.2-B
alembic upgrade 20261226_5a3_2_tpl

# Rollback (preserves existing enrollment rows and template_id columns)
alembic downgrade 20261224_5a3_1_enr
```

---

## 9. Example Industrial 3D Printer Configuration (Reference Only — Not Seeded)

```json
{
  "template": {
    "code": "IND-3DP-MODBUS-STD",
    "name": "Industrial 3D Printer (Modbus TCP)",
    "device_category": "INDUSTRIAL",
    "manufacturer": "Generic Additive",
    "model": "ProPrint-X1",
    "status": "ACTIVE"
  },
  "version": {
    "version_number": 1,
    "version_label": "1.0.0",
    "connectivity_protocol": "MODBUS_TCP",
    "gateway_transport_protocol": "MQTT",
    "management_method": "GATEWAY_MANAGED",
    "protocol_config_json": {
      "port": 502,
      "function_code": 3,
      "polling_interval_sec": 5,
      "timeout_ms": 2000,
      "retries": 2,
      "uplink_protocol": "MQTT"
    },
    "capabilities_json": ["TELEMETRY", "HEARTBEAT"],
    "metadata_schema_json": {
      "type": "object",
      "properties": {
        "nozzle_diameter_mm": { "type": "number" },
        "build_volume": { "type": "string" }
      }
    },
    "status": "DRAFT"
  },
  "sensors": [
    {
      "code": "NOZZLE_TEMP",
      "name": "Nozzle Temperature",
      "sensor_type": "TEMPERATURE",
      "unit": "°C",
      "data_type": "number",
      "min_value": 0,
      "max_value": 350,
      "sampling_interval": 5,
      "calibration_scale": 1.0,
      "calibration_offset": 0.0,
      "is_required": true,
      "display_order": 1,
      "register_mapping_json": {
        "protocol": "MODBUS_TCP",
        "unit_id": 1,
        "function_code": 3,
        "register_address": 0,
        "register_offset": 0,
        "register_count": 1,
        "data_type": "uint16",
        "word_order": "big",
        "byte_order": "big",
        "scale": 0.1,
        "offset": 0.0
      }
    },
    {
      "code": "BED_TEMP",
      "name": "Build Plate Temperature",
      "sensor_type": "TEMPERATURE",
      "unit": "°C",
      "data_type": "number",
      "min_value": 0,
      "max_value": 150,
      "sampling_interval": 5,
      "is_required": true,
      "display_order": 2,
      "register_mapping_json": {
        "protocol": "MODBUS_TCP",
        "unit_id": 1,
        "function_code": 3,
        "register_address": 1,
        "register_offset": 0,
        "register_count": 1,
        "data_type": "uint16",
        "word_order": "big",
        "byte_order": "big",
        "scale": 0.1,
        "offset": 0.0
      }
    },
    {
      "code": "POWER",
      "name": "Power Consumption",
      "sensor_type": "POWER",
      "unit": "W",
      "data_type": "number",
      "min_value": 0,
      "max_value": 5000,
      "sampling_interval": 5,
      "is_required": true,
      "display_order": 3,
      "register_mapping_json": {
        "protocol": "MODBUS_TCP",
        "unit_id": 1,
        "function_code": 3,
        "register_address": 2,
        "register_offset": 0,
        "register_count": 2,
        "data_type": "float32",
        "word_order": "big",
        "byte_order": "big",
        "scale": 1.0,
        "offset": 0.0
      }
    },
    {
      "code": "PRINT_PROGRESS",
      "name": "Print Progress",
      "sensor_type": "CUSTOM",
      "unit": "%",
      "data_type": "number",
      "min_value": 0,
      "max_value": 100,
      "sampling_interval": 5,
      "is_required": true,
      "display_order": 4,
      "register_mapping_json": {
        "protocol": "MODBUS_TCP",
        "unit_id": 1,
        "function_code": 3,
        "register_address": 4,
        "register_offset": 0,
        "register_count": 1,
        "data_type": "uint16",
        "word_order": "big",
        "byte_order": "big",
        "scale": 0.1,
        "offset": 0.0
      }
    }
  ]
}
```

> Note: No `host`, `ip_address`, `serial_number`, `device_id`, or credentials appear in the template above. Those belong strictly in deployment-level `devices`, `gateways`, `device_protocol_configs`, and `device_credentials`.

---

## 10. Deferred Phase 5A.3.2-C Responsibilities

- `schemas/`, `repositories/`, `services/`, `validators/`, and `api/` implementations
- `TenantGuard.device_template` and `TenantGuard.device_template_version` helpers
- Publishing workflow with immutability locks, UTC `published_at` enforcement, and audit logging
- Forbidden-key JSON validator enforcement (blocking secrets, IPs, serial numbers, UUIDs)
- Cross-project check on `DeviceTemplateAssignment` creation (`device.gateway.project_id == version.template.project_id`)
- Explicit UTC offset / `Z` API response serialization
- Template-driven enrollment provisioning & sensor instantiation
- Frontend Template Catalog / Version / Assignment UI pages
- Safe optional seeding & explicit user-initiated assignment for existing devices (e.g. `VES-3DP-002` remains untouched and `PENDING`)
