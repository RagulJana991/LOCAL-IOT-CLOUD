# LocalIoTCloud architecture and progress

[Project overview](../README.md) · [Backend](../backend/README.md) · [Frontend](../frontend/README.md)

## Two computers, two independent connections

In the two-computer lab, **PC1** hosts LocalIoTCloud. **PC2** runs the [Virtual Edge Simulator](https://github.com/RagulJana991/LOCAL-IOT-VES), which can act as a gateway and publish simulated readings. A physical gateway can fill the same role.

A healthy gateway connection does not establish that a machine is reporting data. For example, the server can receive MQTT heartbeats while a Modbus TCP read times out. The [device runtime API](../backend/app/modules/devices/api/device_config_router.py) exposes both states, and the [connectivity panel](../frontend/src/features/devices/components/DeviceConnectivityTab.tsx) shows them separately.

| Question | Where to look |
| --- | --- |
| How should the gateway interpret a register? | The [sensor schema](../backend/app/modules/sensors/schemas/sensor.py) defines the register address, data type, word order, scale and offset. |
| Can the gateway reach its equipment? | The industrial profile and southbound verification routes are in the [device configuration router](../backend/app/modules/devices/api/device_config_router.py). |
| Did PC1 receive a valid reading? | The [ingestion service](../backend/app/modules/telemetry/services/telemetry_ingest_service.py) validates readings. A heartbeat or a connectivity probe alone should leave the measurement history unchanged. |
| Did the sample reach storage and subscribers? | Trace the [telemetry worker](../backend/app/modules/telemetry/services/telemetry_worker.py), [history API](../backend/app/modules/telemetry/api/telemetry_router.py) and [live telemetry view](../frontend/src/features/telemetry/components/DeviceLiveTelemetryTab.tsx). |

### Compare the edge and server profiles

The [VES diagnostics](https://github.com/RagulJana991/LOCAL-IOT-VES/blob/main/docs/verification.md) cover two printer layouts. The local demo reads four single-register values. The [sample PC1 profile](https://github.com/RagulJana991/LOCAL-IOT-VES/blob/main/backend/tests/fixtures/pc1_modbus_profile_sanitized.json) uses five registers for four sensors because power occupies two registers.

For an active device, the [server profile endpoint](../backend/app/modules/telemetry/api/telemetry_router.py) returns its register mappings. The [VES sync service](https://github.com/RagulJana991/LOCAL-IOT-VES/blob/main/backend/app/modules/runtime/service.py) validates them before replacing the local configuration. This is separate from verifying that a newly assigned device template reaches PC2.

## A sample's lifecycle

1. **Map the sensor.** In the [printer fixture](../backend/tests/test_phase5_modbus_tcp.py), the gateway reads one unsigned 16-bit holding register at address 0 for unit 1. With a scale of 0.1 and offset of 0, a raw value of 2154 represents 215.4 °C.
2. **Accept the event.** The gateway sends the engineering value and a stable event ID. The [HTTP ingestion path](../backend/app/modules/telemetry/services/telemetry_ingest_service.py) uses the device and event ID to detect retries for 24 hours.
3. **Process the reading.** The [queue](../backend/app/modules/telemetry/services/queue_manager.py) appends an event to Redis Streams. The [processing engine](../backend/app/modules/telemetry/services/processing_engine.py) applies any additional sensor calibration configured in MySQL. Keep calibration neutral when the gateway has already applied the full conversion.
4. **Store and publish.** The worker writes to InfluxDB, publishes live updates through Redis Pub/Sub and evaluates rules. Browser subscriptions and device uploads use separate WebSocket routes.
5. **Recover interrupted work.** The [stream consumer](../backend/app/modules/telemetry/services/stream_consumer.py) can reclaim stale messages. If a message reaches the retry limit, the worker moves it to the dead-letter stream for inspection.

## Device template progress

The [31 December 2026 update](https://github.com/RagulJana991/LOCAL-IOT-CLOUD/commit/67363ba5f5cbc249309b3c9c9866f1856244efb9) brings device templates through **Phase 5A.3.2-F**. The application [version](../VERSION) is tracked separately.

| Phase | What an operator can do | Implementation |
| --- | --- | --- |
| 5A.3.1 | Register a device with a token. A new registration starts pending and inactive. | [Enrollment](../backend/app/modules/device_provisioning/api/enrollment_router.py) |
| 5A.3.2-B | Keep a history of assignments with at most one active assignment per device. | [Template database](../backend/alembic/versions/20261226_phase5a3_2_device_templates.py) |
| 5A.3.2-C | Create templates, publish versions, compare sensor mappings and manage assignments. | [API contract](phase5a3_2_template_api_contract.md) |
| 5A.3.2-D | Browse the template library, build a template in the wizard and compare versions side by side. | [Management screens](phase5a3_2_template_frontend.md) |
| 5A.3.2-E | Preview inherited settings, check register conflicts and apply a template while preserving custom sensors. | [Configuration inheritance](phase5a3_2_template_inheritance.md) |
| 5A.3.2-F | Preview a version change, take a snapshot during the upgrade and restore a previous configuration. | [Upgrades and rollback](phase5a3_2f_template_upgrades.md) |

### How a template change works

The [template router](../backend/app/modules/device_templates/api/router.py) exposes 31 operations under `/api/v1`. The [Template tab](../frontend/src/features/device-templates/components/DeviceTemplateTab.tsx) uses six of them to manage updates and recovery. All paths below are relative to `/api/v1/devices/{device_id}/`.

| Task | Request | Behaviour |
| --- | --- | --- |
| Check for updates | `GET template-updates` | Lists available upgrades and indicates whether rollback is available. |
| Preview an upgrade | `POST template-upgrade/preview` | Returns a configuration diff and a fingerprint without changing device records. |
| Apply the upgrade | `POST template-upgrade` | Saves the pre-upgrade snapshot and applies the change in one transaction. |
| Review history | `GET template-snapshots` | Lists saved snapshots for this device. |
| Preview a rollback | `POST template-rollback/preview` | Identifies the sensors that would change if the selected snapshot were restored. |
| Restore the snapshot | `POST template-rollback` | Saves the current configuration before restoring the selected one. |

If the configuration changes between preview and approval, the [upgrade engine](../backend/app/modules/device_templates/services/upgrade_engine.py) rejects the stale fingerprint with HTTP 409. Run the preview again and review the new diff before applying it.

The [printer test](../backend/tests/test_phase5a3_2f_upgrades.py) checks that the first printer keeps Modbus port `503` and the reference printer stays on port `504`. It also checks that a simulated database failure leaves the original assignment intact and that a second upgrade reuses the original sensor IDs.

### Verify the edge connection

A successful server upgrade on PC1 returns `runtime_synchronized: false`. This records the scope of the operation. Confirm the following separately before treating the new sensors as live.

1. On PC1, check the assigned version and active sensor mappings. In the [printer scenario](phase5a3_2f_template_upgrades.md), version 1.1.0 adds `MOTOR_CURRENT` at register 5 and `CHAMBER_TEMP` at register 6.
2. On PC2, confirm the simulator supports both registers, synchronise the active device profile and compare the mappings with PC1.
3. Poll the printer and publish a fresh sample. Check its value and timestamp in [live telemetry](../frontend/src/features/telemetry/components/DeviceLiveTelemetryTab.tsx) and [stored history](../frontend/src/pages/TelemetryHistory.tsx).

## Verification history

These results come from separate local development runs recorded on 26 December 2026. They predate the Phase F upgrade tests.

| Code under test | Recorded result | Scope |
| --- | --- | --- |
| Phase B | 51 backend tests passed, including 8 template tests | The template suite uses isolated SQLite databases and checks that the schema compiles for MySQL. |
| Phase C | 58 backend tests passed | Template API checks. |
| Phase E | 63 backend tests passed with 21 warnings, 7 frontend validation tests passed, frontend build passed | Inheritance checks. Live PC2 synchronization and a disposable MySQL 8.4 integration run were still pending. |

The [September release report](../RELEASE-TEST-REPORT.md) refers to an earlier package and test scope. The [backend guide](../backend/README.md#regression-coverage) lists the current suites and the [frontend guide](../frontend/README.md#test-template-forms) covers template validation and request payloads.

## Module reference

These earlier guides describe individual modules. For current route names, worker behaviour and database constraints, follow the links to source and tests above.

| Area | Guides |
| --- | --- |
| Accounts and ownership | [Organisations](organization.md), [tenants](tenant.md), [projects](project.md) |
| Equipment | [Gateways](gateway.md), [devices](device.md), [sensors](sensor.md) |
| Monitoring | [Telemetry](telemetry.md), [dashboards](dashboard.md), [widgets](widget.md) |
| Automation | [Rules](rule.md), [alerts](alert.md) |

### Maintaining the module guides

Add a guide after the module reaches its v1.0 milestone. Describe its purpose, architecture, database schema, API endpoints, business rules, errors, relationships, source files, test coverage and change history. Keep planned behaviour in the implementation plan.
