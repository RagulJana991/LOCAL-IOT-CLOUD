# Phase 5A.3.2-C — Reusable Device Template API Contract

This document defines the REST API contract, validation rules, authorization boundaries, lifecycle semantics, and reference industrial 3D printer configuration for **LocalIoTCloud Phase 5A.3.2-C** (PC1 backend only).

- **Base URL**: `/api/v1`
- **Database Schema Revision**: `20261226_5a3_2_tpl` (reuses Phase 5A.3.2-B tables without schema changes)
- **Timestamp Format**: Explicit UTC ISO 8601 (`Z` suffix, e.g. `2026-12-26T09:30:00Z`)
- **Unknown Input Fields**: Rejected (`ConfigDict(extra="forbid")`, HTTP `422`)
- **Scope Boundary**: Assignments in Phase 5A.3.2-C manage **association metadata only**. Full sensor instantiation and runtime configuration inheritance belong to Phase 5A.3.2-E.

---

## 1. Authentication & Authorization

All endpoints require a valid user JWT (`Authorization: Bearer <access_token>`), mounted under `user_auth` in `app/api/v1/router.py`.

| Capability | Roles Allowed | Enforcement |
| --- | --- | --- |
| Read templates, versions, sensors, assignments, history, preview | `Super Admin`, `Org Admin`, `Operator` | `has_permission(role, "project:read") or has_permission(role, "view:projects")` |
| Create/update/duplicate/archive templates | `Super Admin`, `Org Admin` | `require_template_admin(scope)` → `403` otherwise |
| Create/update/publish/deprecate versions | `Super Admin`, `Org Admin` | `require_template_admin(scope)` → `403` otherwise |
| Add/update/delete draft sensors | `Super Admin`, `Org Admin` | `require_template_admin(scope)` → `403` otherwise |
| Assign published template version to device | `Super Admin`, `Org Admin` | `require_template_admin(scope)` → `403` otherwise |
| Read/write templates as `Viewer` | Denied (`403`) | Viewer lacks `project:read` and `view:projects` |
| Direct UUID access outside org/tenant scope | Denied (`404`) | `TenantGuard` prevents resource existence enumeration |

TenantGuard scoped helpers:
- `TenantGuard.device_template(db, template_id, scope)`
- `TenantGuard.device_template_version(db, version_id, scope)`
- `TenantGuard.device_template_sensor(db, sensor_id, scope)`
- `TenantGuard.device_template_assignment(db, assignment_id, scope)`

---

## 2. Endpoint Inventory

### 2.1 Template Catalog

| Method | Path | Success | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/device-templates` | `201` | Create template + automatic initial `DRAFT` version (`v1`) |
| `GET` | `/api/v1/device-templates` | `200` | List templates (`project_id`, `search`, `status`, `device_category`, `protocol`, `page`, `page_size`) |
| `GET` | `/api/v1/device-templates/{template_id}` | `200` | Get template detail with version summaries |
| `PATCH` | `/api/v1/device-templates/{template_id}` | `200` | Update permitted metadata (`name`, `description`, `device_category`, `manufacturer`, `model`, `status`) |
| `POST` | `/api/v1/device-templates/{template_id}/duplicate` | `201` | Clone template (and chosen/latest version + sensors) into an independent `DRAFT` template |
| `POST` | `/api/v1/device-templates/{template_id}/archive` | `200` | Archive template while preserving all versions, devices, history, and telemetry |

### 2.2 Template Versions

| Method | Path | Success | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/device-templates/{template_id}/versions` | `201` | Create `DRAFT` version (optionally cloning config & sensors from `clone_from_version_id`) |
| `GET` | `/api/v1/device-templates/{template_id}/versions` | `200` | List versions (`status` filter optional) |
| `GET` | `/api/v1/template-versions/{version_id}` | `200` | Get version detail including config, capabilities, metadata schema, and sensors |
| `PATCH` | `/api/v1/template-versions/{version_id}` | `200` | Edit a `DRAFT` version (blocked with `409` once published/deprecated) |
| `POST` | `/api/v1/template-versions/{version_id}/publish` | `200` | Validate & transition `DRAFT -> PUBLISHED` (sets UTC `published_at` & `published_by`) |
| `POST` | `/api/v1/template-versions/{version_id}/deprecate` | `200` | Transition `PUBLISHED -> DEPRECATED` (preserves snapshot & existing assignments) |
| `GET` | `/api/v1/template-versions/{version_id}/compare?target_version_id=<id>` | `200` | Diff config fields and sensor definitions (`added`, `removed`, `modified`, `unchanged`) |

### 2.3 Template Sensors

| Method | Path | Success | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/template-versions/{version_id}/sensors` | `201` | Add sensor definition to a `DRAFT` version |
| `GET` | `/api/v1/template-versions/{version_id}/sensors` | `200` | List sensors ordered by `display_order`, `code` |
| `PATCH` | `/api/v1/template-sensors/{sensor_id}` | `200` | Update sensor definition on a `DRAFT` version |
| `DELETE` | `/api/v1/template-sensors/{sensor_id}` | `204` | Remove sensor definition from a `DRAFT` version |

### 2.4 Device Template Preview & Assignments

| Method | Path | Success | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/devices/{device_id}/template-preview` | `200` | Read-only configuration preview (`mutated: false`, `applied_to_runtime: false`) |
| `POST` | `/api/v1/devices/{device_id}/template-assignment` | `201` | Assign a `PUBLISHED` version (metadata-only; atomically supersedes previous `ACTIVE` row) |
| `GET` | `/api/v1/devices/{device_id}/template-assignment` | `200` | Get current `ACTIVE` assignment (`null` if unassigned) |
| `GET` | `/api/v1/devices/{device_id}/template-history` | `200` | Paginated assignment history with `active_assignment` pointer |

---

## 3. Lifecycles

### Template Status
`ACTIVE` → `INACTIVE` / `DEPRECATED` → `ARCHIVED`

- Archival **must** go through `POST /device-templates/{id}/archive` (not `PATCH`).
- Archiving preserves versions, sensors, existing devices, historical assignments, and telemetry.
- Archived templates reject new versions, edits, new device assignments, and new enrollment token/record bindings (`409 Conflict`).

### Version Status
`DRAFT` → `PUBLISHED` → `DEPRECATED`

- Only `DRAFT` versions (and their child sensors) may be edited or deleted.
- `PUBLISHED` and `DEPRECATED` snapshots are immutable (`409 Conflict` on any mutation).
- Publishing a new version **never** automatically modifies existing device assignments.

### Assignment Status
`ACTIVE` → `SUPERSEDED` (on upgrade/rollback/re-assignment) or `REMOVED`

- Database invariant enforces **at most one `ACTIVE` assignment per device** via the stored generated column `active_device_id` and `uq_template_assignment_active_device`.
- Re-assigning locks the device row, transitions the previous `ACTIVE` row to `SUPERSEDED` with UTC `ended_at`, flushes, and inserts the new `ACTIVE` row in a single atomic transaction.

---

## 4. Configuration Security & Protocol Validation

### 4.1 Forbidden Content
Rejected recursively across `protocol_config`, `capabilities`, `metadata_schema`, and sensor `register_mapping` / `default_value`:
- Secrets: `password`, `mqtt_password`, `mqtt_secret`, `api_key`, `auth_token`, `access_token`, `refresh_token`, `enrollment_token`, `private_key`, `passphrase`, `credential`, `credentials`, PEM private key blocks, JWTs, `liot_enr_` tokens.
- Deployment-specific addresses & identity: `host`, `hostname`, `broker_host`, `ip_address`, `endpoint_url`, `base_url`, `device_id`, `device_uuid`, `gateway_id`, `serial_number`, `mac_address`, IPv4/IPv6 literals, MAC literals.
- Note: `metadata_schema.properties.serial_number` is **allowed** as a schema field definition as long as it contains no concrete `default`, `const`, `enum`, or `examples` value.

### 4.2 Supported Reusable Protocol Config Schemas
All schemas enforce `extra="forbid"`:
- `MODBUS_TCP` (primary focus): `port`, `function_code`, `polling_interval_sec`, `timeout_ms`, `retries`, `word_order`, `byte_order`, `register_base`, `zero_based_addressing`, `uplink_protocol` (NO `host`, `ip_address`, or actual `unit_id`).
- `MODBUS_RTU`, `OPC_UA`, `MQTT`, `HTTP`, `COAP`, `WEBSOCKET`: strict reusable-defaults-only schemas (no concrete broker hosts, URLs, serial ports, slave IDs, or credentials).

### 4.3 Modbus Register Mapping Validation
Reuses `ModbusRegisterMapping` from `app.modules.sensors.schemas.sensor`:
- `register_address` in `[0, 65535]`, `register_offset` in `[0, 65535]`, effective end `<= 65535`.
- Strict `register_count` match for `data_type` (`bool`/`uint16`/`int16` = 1; `uint32`/`int32`/`float32` = 2).
- Function code compatibility (`FC 1/2` requires `bool`; `FC 3/4` rejects `bool`).
- `word_order` / `byte_order` in `{"big", "little"}`.
- Non-zero finite `scale` and finite `offset`.
- `polling_interval_sec` in `[1, 86400]`.
- Overlap rejection across all sensors in the same `(unit_id, function_code)` bank.
- Rejected on non-industrial versions (`MQTT`, `HTTP`, `COAP`, `WEBSOCKET`).

---

## 5. Error Responses

| HTTP Status | Meaning |
| --- | --- |
| `400 Bad Request` | Cross-project assignment, mismatched `source_version_id` / `clone_from_version_id`, comparing versions from different templates |
| `401 Unauthorized` | Missing, invalid, or expired JWT |
| `403 Forbidden` | Insufficient role permission (e.g. `Operator` mutating, `Viewer` reading) |
| `404 Not Found` | Resource missing OR outside caller's org/tenant `AccessScope` |
| `409 Conflict` | Duplicate template code, duplicate version label, duplicate sensor code, mutating non-DRAFT version/sensor, assigning non-PUBLISHED version, archived template, concurrent conflict |
| `422 Unprocessable Content` | Unexpected input field, forbidden secret/IP/identity field, invalid Modbus mapping, register overlap, invalid sensor bounds/defaults, incompatible protocol on assignment |

---

## 6. Reference Example — Industrial 3D Printer (Not Seeded)

### Create Template (`POST /api/v1/device-templates`)
```json
{
  "project_id": "<project-uuid>",
  "code": "IND-3DP-MODBUS-STD",
  "name": "Industrial 3D Printer (Modbus TCP)",
  "description": "Reusable blueprint for industrial additive manufacturing printers.",
  "device_category": "INDUSTRIAL",
  "manufacturer": "Generic Additive",
  "model": "ProPrint-X1",
  "initial_version": {
    "version_label": "1.0.0",
    "connectivity_protocol": "MODBUS_TCP",
    "gateway_transport_protocol": "MQTT",
    "management_method": "GATEWAY_MANAGED",
    "protocol_config": {
      "port": 502,
      "function_code": 3,
      "polling_interval_sec": 5,
      "timeout_ms": 2000,
      "retries": 2,
      "uplink_protocol": "MQTT"
    },
    "capabilities": ["TELEMETRY", "HEARTBEAT"],
    "metadata_schema": {
      "type": "object",
      "properties": {
        "serial_number": { "type": "string", "description": "Equipment serial number" },
        "nozzle_diameter_mm": { "type": "number", "minimum": 0.1 }
      }
    }
  }
}
```

### Add Sensor (`POST /api/v1/template-versions/{version_id}/sensors`)
```json
{
  "code": "POWER",
  "name": "Power Consumption",
  "sensor_type": "POWER",
  "unit": "W",
  "data_type": "number",
  "min_value": 0,
  "max_value": 5000,
  "sampling_interval": 5,
  "calibration_scale": 1.0,
  "calibration_offset": 0.0,
  "is_required": true,
  "display_order": 3,
  "register_mapping": {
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
}
```

### Preview (`POST /api/v1/devices/{device_id}/template-preview`)
Response snippet:
```json
{
  "compatible": true,
  "blocking_issues": [],
  "config_state": "PREVIEW_ONLY",
  "applied_to_runtime": false,
  "mutated": false,
  "deployment_separated_fields": [
    "host",
    "ip_address",
    "gateway_id",
    "actual_unit_id",
    "serial_number",
    "mac_address",
    "device_id",
    "credentials"
  ]
}
```

### Assign (`POST /api/v1/devices/{device_id}/template-assignment`)
```json
{
  "template_version_id": "<published-version-uuid>",
  "assignment_source": "MANUAL"
}
```
Response explicitly marks:
```json
{
  "status": "ACTIVE",
  "assignment_mode": "METADATA_ONLY",
  "applied_to_runtime": false,
  "assigned_at": "2026-12-26T09:30:00Z",
  "ended_at": null,
  "runtime_config_note": "Phase 5A.3.2-C records template association metadata only. Device sensors, runtime configuration, credentials, and telemetry are not modified."
}
```

---

## 7. Audit Events

All events are persisted to `audit_logs` (`module="DeviceTemplates"`) transactionally with the mutation:

`TEMPLATE_CREATED`, `TEMPLATE_UPDATED`, `TEMPLATE_DUPLICATED`, `TEMPLATE_ARCHIVED`,
`TEMPLATE_VERSION_CREATED`, `TEMPLATE_VERSION_PUBLISHED`, `TEMPLATE_VERSION_DEPRECATED`,
`TEMPLATE_SENSOR_CREATED`, `TEMPLATE_SENSOR_UPDATED`, `TEMPLATE_SENSOR_REMOVED`,
`TEMPLATE_ASSIGNED`, `TEMPLATE_ASSIGNMENT_SUPERSEDED`.

---

## 8. Deferred Functionality

- Frontend Template Management UI (`Phase 5A.3.2-D`)
- Automatic sensor instantiation & configuration inheritance (`Phase 5A.3.2-E`)
- Automatic credential issuance
- Template-driven enrollment provisioning & live runtime push to PC2
- Optional template seeding and explicit user-initiated assignment for `VES-3DP-002`
