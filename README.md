# LocalIoTCloud

**Self-hosted IoT platform for physical and simulated devices**

[Printer example](#upgrade-one-printer) · [Architecture](docs/README.md) · [Backend setup](backend/README.md) · [Frontend setup](frontend/README.md) · [Virtual Edge Simulator](https://github.com/RagulJana991/LOCAL-IOT-VES)

LocalIoTCloud lets teams manage fleets of devices, collect sensor readings and build live dashboards on their own infrastructure. Each organisation can group its equipment by tenant, project and gateway.

**Phase 5A.3.2-F** adds snapshots, upgrades and rollback to [versioned device templates](docs/README.md#device-template-progress). Operators can preview a change on one device, apply it and restore the previous configuration while keeping the device's connection settings and sensor history.

## Upgrade one printer

Two 3D printers share a four-sensor template. Only one needs motor current and chamber temperature monitoring. The [upgrade regression test](backend/tests/test_phase5a3_2f_upgrades.py) shows how to change `VES-3DP-002` while keeping `VES-3DP-003` on its original version.

| Action on the first printer | Active sensors | What changes |
| --- | ---: | --- |
| Preview v1.1.0 | 4 | The preview lists two new sensors without writing to the database. |
| Apply v1.1.0 | 6 | The server saves a snapshot and adds `MOTOR_CURRENT` and `CHAMBER_TEMP`. |
| Roll back to v1.0.0 | 4 | The two added sensors become inactive. Their records remain available. |
| Apply v1.1.0 again | 6 | The server reactivates the original sensor IDs, keeping earlier readings linked to the same sensors. |

[Run the test](backend/README.md#run-a-focused-test) with an in-memory database or inspect the [upgrade and rollback workflow](docs/phase5a3_2f_template_upgrades.md). The test covers server configuration. [Verifying new readings at the edge](docs/README.md#verify-the-edge-connection) requires a separate check on the gateway.

## Try the 3D printer example

The [Virtual Edge Simulator demo](https://github.com/RagulJana991/LOCAL-IOT-VES#run-the-printer-demo) lets you poll a 3D printer on your laptop. Inspect four sensor readings in the [dashboard capture](https://github.com/RagulJana991/LOCAL-IOT-VES/blob/main/docs/modbus-poll.png), then follow the server-side example below. The local demo runs without a cloud account and leaves the delivery queue empty.

A gateway can stay online even when its printer stops responding. The [Modbus TCP regression test](backend/tests/test_phase5_modbus_tcp.py) shows how the server keeps a failed read from appearing as a real zero in the temperature history.

| Scenario | What the server sees | Expected result |
| --- | --- | --- |
| Valid sample | A gateway publishes `NOZZLE_TEMP` at 215.4 °C. | The worker sends the reading to the time-series writer. |
| Equipment loses contact | MQTT stays online while the gateway reports Modbus offline. | The [connectivity panel](frontend/src/features/devices/components/DeviceConnectivityTab.tsx) can show both states at once. |
| Failed read | The payload contains a numeric zero with `read_ok: false` and bad quality. | Ingestion rejects the sample before it reaches the telemetry stream. |
| Connection check | An operator verifies the Modbus connection. | The probe reports connectivity without adding a measurement. |

The test uses an in-memory stream and captures writes locally. The [backend guide](backend/README.md#run-a-focused-test) shows how to run it.

## How a reading reaches the dashboard

```mermaid
flowchart TD
    A["Equipment"] -->|"Modbus TCP"| B["Gateway or edge simulator"]
    B --> C["Device ingestion"]
    D["Directly connected device"] --> C
    C -->|"Validated readings"| E["Redis Streams"]
    E --> F["Telemetry worker"]
    G[("MySQL")] -->|"Sensor and calibration settings"| F
    F --> H[("InfluxDB")]
    F --> I["Redis Pub/Sub"]
    I --> J["WebSocket clients"]
    F --> K["Rules and alerts"]
```

The **northbound** link carries data from the gateway to the server. The server has ingestion paths for HTTP(S), MQTT, CoAP and WebSockets. The **southbound** link connects the gateway to equipment, such as a Modbus TCP controller.

An HTTP `202 Accepted` response means the API accepted the reading for processing. InfluxDB persistence happens later. The [worker](backend/app/modules/telemetry/services/telemetry_worker.py) can reclaim unacknowledged messages after a restart and move repeatedly failing messages to a dead-letter stream.

## What is available today

| Area | Implementation in this repository |
| --- | --- |
| Device management | [Tenant and project hierarchy](backend/app/api/v1/router.py), [gateway verification](backend/tests/test_gateway_verification.py) and [virtual provisioning](backend/app/modules/device_provisioning/services/virtual_provisioner.py) |
| Enrollment | [Token-based registration](backend/app/modules/device_provisioning/api/enrollment_router.py), with [pending device and retry checks](backend/tests/test_phase5a3_1_enrollment.py) |
| Industrial monitoring | [Register mappings](backend/app/modules/sensors/schemas/sensor.py), [device profiles and connection state](backend/app/modules/devices/api/device_config_router.py) |
| Data and operations | [Live charts](frontend/src/features/telemetry/components/DeviceLiveTelemetryTab.tsx), [dashboard builder](frontend/src/pages/DashboardBuilder.tsx), [rules](backend/app/modules/rules/engine/runner.py) and [report exports](backend/app/modules/reports/api/reports_router.py) |
| Device templates | [31 API operations](backend/app/modules/device_templates/api/router.py), [template library](frontend/src/pages/DeviceTemplateLibraryPage.tsx), [version comparison](frontend/src/pages/DeviceTemplateComparePage.tsx) and [configuration inheritance](backend/app/modules/device_templates/services/inheritance_engine.py) |
| Configuration recovery | [Snapshot model](backend/app/modules/device_templates/models/device_template_snapshot.py), [upgrade and rollback engine](backend/app/modules/device_templates/services/upgrade_engine.py) and [configuration history](frontend/src/features/device-templates/components/TemplateConfigurationHistory.tsx) |

## Start exploring

- **Backend** — [FastAPI, SQLAlchemy, Alembic and pytest](backend/README.md). Start with a focused regression test or run the API against development services.
- **Frontend** — [React, TypeScript and Vite](frontend/README.md). Trace a device from enrollment to live telemetry.
- **Deployment** — [Docker Compose](docker-compose.yml) defines the API, workers, Nginx, Mosquitto, MySQL, Redis and InfluxDB. Supply local configuration and certificates before starting the stack.

To connect a simulator to your own server, follow the [two-computer setup](https://github.com/RagulJana991/LOCAL-IOT-VES/blob/main/backend/README.md#connect-to-localiotcloud).
