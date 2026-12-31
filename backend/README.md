# LocalIoTCloud backend

[Project overview](../README.md) · [Architecture and progress](../docs/README.md) · [Frontend](../frontend/README.md)

FastAPI serves the management and device APIs. [SQLAlchemy](app/database/connection.py) connects the application to MySQL, and Alembic manages schema changes. Separate workers handle telemetry, MQTT, CoAP, commands and notifications. MySQL holds configuration and device state, Redis carries work and live updates, and InfluxDB stores time-series data.

## Prepare a development environment

Use Python 3.12, as in the [backend image](Dockerfile). Starting at the repository root, create a virtual environment.

```sh
cd backend
python -m venv .venv
```

Activate it with `./.venv/Scripts/Activate.ps1` in PowerShell, or `source .venv/bin/activate` in a POSIX shell. Keep the working directory at `backend/` for the commands below.

```sh
python -m pip install -r requirements.txt
```

If no local `.env` exists, copy [.env.example](.env.example) to `.env` in `backend/`. Fill in the [settings](app/config/settings.py) for your development environment, including the application and JWT secrets, MySQL credentials, Redis connection and InfluxDB token, organisation and bucket. Keep local secrets out of version control.

## Run a focused test

The [Modbus example](../README.md#try-the-3d-printer-example) uses a simulated gateway, an in-memory database and a test stream. This test checks that a failed equipment read does not create a measurement and that a valid reading reaches the writer.

```sh
python -m pytest -q tests/test_phase5_modbus_tcp.py::test_independent_northbound_southbound_states_and_failed_read_rejection
```

To trace the [printer upgrade](../README.md#upgrade-one-printer), run the following test from `backend/`. It uses SQLite in memory and checks preview, upgrade, repeated requests, rollback and reactivation of the same two sensor IDs.

```sh
python -m pytest -q tests/test_phase5a3_2f_upgrades.py::test_full_upgrade_idempotency_rollback_and_reupgrade
```

To exercise all four template suites together, run the following command.

```sh
python -m pytest -q tests/test_phase5a3_2_templates.py tests/test_phase5a3_2_template_api.py tests/test_phase5a3_2e_inheritance.py tests/test_phase5a3_2f_upgrades.py
```

## Run the API and worker locally

Use an isolated development database. Start MySQL, Redis and InfluxDB and make sure the settings point to those services. If using the [Compose configuration](../docker-compose.yml), check its host port mappings and certificate mounts. A host process and a container can use different database addresses.

Apply the migrations to the development database, then start FastAPI.

```sh
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

In a second terminal, activate the same environment in `backend/` and start the telemetry worker if it is not already running under Compose.

```sh
python -m app.workers.telemetry_worker
```

The API alone can accept HTTP submissions. The worker processes the queued samples. MQTT also needs Mosquitto and the [MQTT worker](app/workers/mqtt_worker.py). CoAP uses its [own worker](app/workers/coap_worker.py).

| Local check | What it establishes |
| --- | --- |
| `GET /healthz` | The [API process](app/main.py) responds. |
| `GET /readyz` | MySQL, Redis and InfluxDB pass readiness checks. A failed check returns HTTP 503. |
| `GET /docs` | The API reference lists the routes loaded by this server. |

Use `http://127.0.0.1:8000` for these local checks. A ready API does not establish that a gateway is online or a worker is consuming messages.

## Trace one HTTP sample

For an active test device with a registered `NOZZLE_TEMP` sensor, the default endpoint is `POST /api/v1/devices/{device_id}/telemetry`. The [HTTP test](tests/test_phase4_protocols.py) supplies the device credential through the `X-Device-Key` header. The example below contains only the request body.

```json
{
  "sensor": "NOZZLE_TEMP",
  "value": 218.6,
  "timestamp": "2026-12-17T08:15:30Z",
  "event_id": "http-evt-001"
}
```

- **First delivery** — The [ingestion service](app/modules/telemetry/services/telemetry_ingest_service.py) returns an accepted outcome. The API responds with HTTP 202, `enqueued: true`, `duplicate: false` and `downstream_persisted: false`.
- **Retry** — Reuse the event ID only for the same sample. Within the deduplication window, the service reports `duplicate: true` without adding another stream entry.
- **Readback** — Check the [latest or historical telemetry routes](app/modules/telemetry/api/telemetry_router.py) after worker processing. The [runtime endpoint](app/modules/devices/api/device_config_router.py) reports connection state separately.

## Regression coverage

Run the complete suite from `backend/` with `python -m pytest -q tests`. Some tests bind local sockets. The table counts test functions in the Phase 5A.3.2-F source. See [verification history](../docs/README.md#verification-history) for earlier run results.

| Suite | Tests | Main checks |
| --- | ---: | --- |
| [Gateway verification](tests/test_gateway_verification.py) | 15 | Reachability, protocol-specific checks and gateway state |
| [Template database](tests/test_phase5a3_2_templates.py) | 8 | Versions, assignment history, isolation and migration |
| [Template API](tests/test_phase5a3_2_template_api.py) | 7 | Version lifecycle, sensor validation, access control and assignments |
| [Configuration inheritance](tests/test_phase5a3_2e_inheritance.py) | 5 | Device creation, custom sensors, register conflicts and transaction rollback |
| [Upgrades and rollback](tests/test_phase5a3_2f_upgrades.py) | 5 | Snapshots, stale previews, access checks, atomic failure recovery and sensor reactivation |
| [Telemetry workers](tests/test_redis_telemetry_and_worker_health.py) | 6 | Acknowledgement, restart recovery and worker health |
| [Device classification](tests/test_device_classification_and_provisioning.py) | 4 | Management modes, virtual devices and capability checks |
| [Device protocols](tests/test_phase4_protocols.py) | 4 | HTTP, CoAP, WebSockets and report integration |
| [Reports](tests/test_reports_telemetry_export.py) | 4 | CSV, Excel, PDF and tenant boundaries |
| [Record cleanup](tests/test_hard_delete.py) | 4 | Device and hierarchy cleanup |
| [Modbus TCP](tests/test_phase5_modbus_tcp.py) | 3 | Register mappings and failed-read handling |
| [Enrollment](tests/test_phase5a3_1_enrollment.py) | 3 | Registration, retries, token lifecycle and access control |
| **Total** | **68** | **12 suites** |

## License

Private — All rights reserved.
