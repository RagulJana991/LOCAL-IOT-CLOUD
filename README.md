# LocalIoTCloud

**Self-hosted IoT platform for physical and simulated devices**

[Architecture and progress](docs/README.md) · [Backend setup](backend/README.md) · [Frontend setup](frontend/README.md) · [Regression tests](backend/tests/) · [Virtual Edge Simulator](https://github.com/RagulJana991/LOCAL-IOT-VES)

LocalIoTCloud lets teams register equipment, collect sensor readings, build live dashboards and investigate failures on their own infrastructure. A single server can host multiple organisations. Each organisation groups its devices by tenant, project and gateway.

**What happens when a gateway stays online but a sensor stops responding?** The platform tracks the two connections separately. An operator can see that the sensor link is down without a false zero appearing in the temperature history.

## Try the 3D printer example

**Start at the edge.** The [Virtual Edge Simulator demo](https://github.com/RagulJana991/LOCAL-IOT-VES#run-the-printer-demo) lets you poll a 3D printer on your laptop. Inspect four sensor readings in the [dashboard capture](https://github.com/RagulJana991/LOCAL-IOT-VES/blob/main/docs/modbus-poll.png), then follow the server-side example below. The local demo runs without a cloud account and leaves the delivery queue empty.

The [Modbus TCP regression test](backend/tests/test_phase5_modbus_tcp.py) follows a printer's nozzle temperature from a register mapping to a worker. You can inspect the scenario without hardware or an account.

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
| Reusable templates | [Versioned templates](backend/app/modules/device_templates/models/device_template_version.py), [sensor definitions](backend/app/modules/device_templates/models/device_template_sensor.py) and [assignment history](backend/app/modules/device_templates/models/device_template_assignment.py) |

**Public code through Phase 5A.3.2-B.** This snapshot contains the template database layer. Later local work includes the template API, management screens and configuration previews. The [progress notes](docs/README.md#device-template-progress) distinguish those changes from the code in this checkout and identify the remaining edge synchronization work.

## Start exploring

- **Backend** — [FastAPI, SQLAlchemy, Alembic and pytest](backend/README.md). Start with a focused regression test or run the API against development services.
- **Frontend** — [React, TypeScript and Vite](frontend/README.md). Trace a device from enrollment to live telemetry.
- **Deployment** — [Docker Compose](docker-compose.yml) defines the API, workers, Nginx, Mosquitto, MySQL, Redis and InfluxDB. Supply local configuration and certificates before starting the stack.

To connect a simulator to your own server, follow the [two-computer setup](https://github.com/RagulJana991/LOCAL-IOT-VES/blob/main/backend/README.md#connect-to-localiotcloud).
