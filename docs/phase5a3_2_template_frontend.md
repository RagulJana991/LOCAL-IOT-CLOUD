# Phase 5A.3.2-D — Visual Device Template Management Frontend

This document describes the React + MUI v9 frontend implementation for reusable, version-controlled industrial device templates integrated with the Phase 5A.3.2-C FastAPI backend.

- **Module Path**: `frontend/src/features/device-templates/`
- **Pages**: `frontend/src/pages/DeviceTemplate*.tsx`
- **Backend API Base**: `/api/v1` (via existing authenticated Axios instance)
- **Alembic Revision Reused**: `20261226_5a3_2_tpl` (no database or migration changes)

---

## 1. Routes & Navigation

Mounted under **Infrastructure & Devices → Device Templates** in `Sidebar.tsx` (visible to `Super Admin`, `Org Admin`, and `Operator`; hidden from `Viewer`):

| Route | Component | Access |
| --- | --- | --- |
| `/device-templates` | `DeviceTemplateLibraryPage` | Read (`Super Admin`, `Org Admin`, `Operator`) |
| `/device-templates/new` | `DeviceTemplateCreatePage` | Admin (`Super Admin`, `Org Admin`); supports `?templateId=&versionId=` draft resume |
| `/device-templates/:templateId` | `DeviceTemplateDetailsPage` | Read (edits restricted to Admins on `DRAFT` versions) |
| `/device-templates/:templateId/versions/:versionId` | `DeviceTemplateDetailsPage` | Read (specific version selected) |
| `/device-templates/:templateId/compare` | `DeviceTemplateComparePage` | Read (`?source=&target=` query params supported) |

---

## 2. Frontend Architecture

```text
frontend/src/features/device-templates/
├── api/deviceTemplateApi.ts             # All 21 typed backend API wrappers
├── types/index.ts                       # Exact DTOs matching Phase C Pydantic schemas
├── hooks/
│   ├── useDeviceTemplates.ts            # Catalog, server-side KPI counts, hierarchy, CRUD
│   ├── useTemplateVersions.ts           # Versions, compare, publish, deprecate
│   ├── useTemplateSensors.ts            # Draft sensor CRUD
│   └── useTemplateAssignments.ts        # Preview/assign/active/history hooks (reserved for Phase E UI)
├── components/
│   ├── TemplateStatusChip.tsx           # Status & protocol chips
│   ├── TemplateAccessDenied.tsx         # Role access denial state
│   ├── TemplateFilters.tsx              # Search, Org/Tenant/Project, status, protocol, category, view toggle
│   ├── TemplateCard.tsx                 # Grid view card
│   ├── TemplateTable.tsx                # Table view
│   ├── TemplateOverview.tsx             # Identity, ownership, classification, UTC timestamps
│   ├── TemplateWizard.tsx               # 7-step creation & resume wizard
│   ├── TemplateGeneralInfo.tsx          # Step 1
│   ├── TemplateClassification.tsx       # Step 2
│   ├── ProtocolConfigurationEditor.tsx  # Step 3 & Details tab (all 7 protocols)
│   ├── TemplateSensorEditor.tsx         # Step 4 & Details tab
│   ├── RegisterMappingEditor.tsx        # Step 5 & Details tab
│   ├── RegisterAllocationView.tsx       # Visual Modbus slot allocation & conflict view
│   ├── CapabilityEditor.tsx             # Step 6 & Details tab
│   ├── MetadataSchemaEditor.tsx         # Step 6 & Details tab
│   ├── TemplateReview.tsx               # Step 7
│   ├── TemplateVersionHistory.tsx       # Details Version History tab
│   ├── TemplateVersionComparison.tsx    # Config + sensor diff renderer
│   ├── PublishTemplateDialog.tsx
│   ├── DuplicateTemplateDialog.tsx
│   └── ArchiveTemplateDialog.tsx
└── utils/
    ├── templateFormatting.ts            # Reuses enrollment UTC helpers + RBAC + labels
    ├── templateValidation.ts            # Client-side schema/security/register validators
    └── templateValidation.test.ts       # Node built-in unit tests
```

---

## 3. API Integration (All 21 Operations)

Uses the existing `frontend/src/services/api/axios.ts` instance (no duplicated JWT logic).
All server-side KPI counts on the Template Library (`Total`, `Active`, `Deprecated`, `Archived`) are fetched via `page_size=1` queries against `GET /api/v1/device-templates` — never computed from the currently loaded page.

- Catalog: `create`, `list`, `get`, `update`, `duplicate`, `archive`
- Versions: `create`, `list`, `get`, `update`, `publish`, `deprecate`, `compare`
- Sensors: `add`, `list`, `update`, `delete`
- Assignments (wrapped & cached for future Phase 5A.3.2-E UI): `preview`, `assign`, `getCurrent`, `getHistory`

---

## 4. Seven-Step Template Creation Wizard

1. **General Information**: Org → Tenant → Project selector, name, code, manufacturer, model, description.
2. **Device Classification**: Device category, management method, equipment protocol, optional gateway uplink transport.
3. **Protocol Configuration**: Dynamic schema-exact editors for `MODBUS_TCP`, `MODBUS_RTU`, `OPC_UA`, `MQTT`, `HTTP`, `COAP`, and `WEBSOCKET`. Excludes credentials, passwords, tokens, IPs, hosts, and actual slave unit IDs.
4. **Sensor Definitions**: Dynamic add/edit/duplicate/remove with separate telemetry `data_type` vs Modbus register encoding type.
5. **Register Mapping** (shown for industrial protocols): Function code, address, offset, count, register type, byte/word order, scale, offset, polling override, relative `unit_id`, and live visual register allocation with overlap detection.
6. **Capabilities & Metadata**: Quick presets + custom capability keys; visual metadata schema property builder permitting `serial_number` field definitions without concrete values.
7. **Review & Publish**: Full summary, validation checklist, register count, `Save Draft`, and `Publish Template`.

Draft persistence & retry safety:
- Creating a template automatically creates the initial `v1` `DRAFT` version on the backend. The wizard reuses that returned `versionId` and never creates a second initial draft.
- Once created, `savedTemplateId` and `savedVersionId` are retained in state so retries after partial sensor failures update the existing draft instead of creating duplicates.
- Unsaved edits trigger a `beforeunload` warning.

---

## 5. Permissions & UTC Handling

- **Super Admin / Org Admin**: Read, create, edit drafts, publish, duplicate, archive, deprecate.
- **Operator**: Read-only access (library, details, versions, compare); all mutation controls hidden.
- **Viewer**: Access denied state shown; sidebar item hidden.
- **UTC Timestamps**: Reuses `parseApiUtcDate`, `formatDateTime`, and `formatRelativeTime` from `features/enrollment/utils/enrollmentUtils.ts` with zero regressions to the enrollment UI.

---

## 6. Testing & Verification Commands

```bash
cd frontend

# TypeScript validation
npx tsc -b

# Lint new & modified files
npx oxlint src/features/device-templates src/pages/DeviceTemplate*.tsx src/layouts/Sidebar.tsx src/routes/routes.tsx

# Unit tests (Node 24 built-in test runner)
node --test src/features/device-templates/utils/templateValidation.test.ts

# Production build
npm run build

# Start dev server (proxies /api -> http://127.0.0.1:8000)
npm run dev
```

---

## 7. Known Limitations

- Sensor count per version is shown inside Template Details and Version History (`GET /device-templates/{id}` / `GET /template-versions/{id}`), not on Template Library cards/table because the list summary DTO (`DeviceTemplateSummary`) omits `sensor_count` to avoid N+1 API calls.
- Operational device assignment UI, automatic sensor instantiation, and runtime config inheritance are intentionally deferred to Phase 5A.3.2-E.
- `MODBUS_RTU` and `OPC_UA` editors clearly state schema-only support (no live runtime polling claimed).
- No templates are automatically seeded, and `VES-3DP-002` remains untouched.
