# Phase 5 Gateway-Managed Modbus TCP Contract (PC1 LocalIoTCloud Server)

This document describes the PC1 (`150.50.170.2`) interfaces and runtime model for gateway-managed Modbus TCP industrial devices connected through PC2 (`150.50.170.1`).

---

## 1. Connectivity & Uplink Separation

- **Equipment connectivity (`connectivity_protocol`)**: `MODBUS_TCP` (southbound industrial protocol).
- **Management method (`management_method`)**: `GATEWAY_MANAGED`.
- **Gateway uplink (`gateway_transport_protocol`)**: `MQTT` (northbound gateway-to-cloud transport; also configurable via `uplink_protocol` in `DeviceProtocolConfig`).
- **Runtime states (`GET /api/v1/devices/{device_id}/protocol-runtime`)**:
  - `northbound_state`: gateway uplink state (`ONLINE`, `AWAITING_HEARTBEAT`, `OFFLINE`, etc.)
  - `southbound_state`: equipment Modbus read state (`ONLINE`, `AWAITING_READ`, `OFFLINE`, `ERROR`)
  - `southbound_details`: structured health counters (`successful_reads`, `failed_reads`, `last_success_at`, `last_failure_at`, `last_error`, `latency_ms`, `host`, `port`, `unit_id`)

---

## 2. Device-Authenticated Modbus Profile & Southbound Reporting

### Fetch Authoritative Register Mappings
- **Endpoint**: `GET https://150.50.170.2/api/v1/devices/{device_id}/modbus-profile`
- **TLS CA**: `deployment/certificates/ca/localiot-ca.crt`
- **Auth Header**: `X-Device-Key: liot_dvc_<key_id>.<secret>`
- **Response (`200 OK`)**: Returns `device_id`, `device_code`, `gateway_id`, `gateway_code`, `equipment_protocol`, `gateway_uplink_protocol`, `mqtt_telemetry_topic`, `mqtt_status_topic`, `modbus_tcp` settings (`host`, `port`, `unit_id`, `function_code`, `polling_interval_sec`, `timeout_ms`, `retries`, `uplink_protocol`), and `sensor_mappings` (per-sensor `unit_id`, `function_code`, `register_address`, `register_offset`, `register_count`, `data_type`, `word_order`, `byte_order`, `scale`, `offset`, `polling_interval_sec`).

### Report Southbound Health Independently
- **HTTP Endpoint**: `POST https://150.50.170.2/api/v1/devices/{device_id}/southbound-status` (`X-Device-Key`)
- **MQTT Status Topic**: `localiot/v1/devices/{device_id}/status` (MQTTS port `8883`, username `<device_id>`, password `<separate_mqtt_password>`)
- **Payload Fields**:
  ```json
  {
    "southbound_protocol": "MODBUS_TCP",
    "state": "OFFLINE",
    "read_ok": false,
    "host": "150.50.170.1",
    "port": 502,
    "unit_id": 1,
    "error": "Modbus read timeout",
    "latency_ms": null
  }
  ```

---

## 3. MQTT Northbound Telemetry & Failed Read Rejection

- **Broker**: `150.50.170.2:8883` (TLS with `localiot-ca.crt`)
- **Topic**: `localiot/v1/devices/{device_id}/telemetry`
- **Accepted Telemetry Payload**:
  ```json
  {
    "sensor": "NOZZLE_TEMP",
    "value": 215.0,
    "timestamp": "2026-12-18T06:30:00Z",
    "event_id": "evt-unique-id",
    "read_ok": true,
    "quality": "GOOD"
  }
  ```
- **Failed Read Guard**:
  - Payloads with `read_ok: false`, `quality` in `{"BAD", "ERROR", "FAULT", "TIMEOUT", "UNCERTAIN"}`, `status` in `{"ERROR", "FAILED", "OFFLINE", "TIMEOUT"}`, or `value: null` are **rejected** by MQTT listener and `POST /devices/{device_id}/telemetry` (HTTP `422`).
  - Failed reads update `southbound_status` (`ERROR` / `OFFLINE`) without enqueueing synthetic telemetry measurements or advancing sensor measurement timestamps.

---

## 4. Provisioned Laboratory Entities (PC1)

Existing Phase 4 test entities (`VES -3DP-001`, `VES-HTTP-3DP-01`, `VES-COAP-3DP-01`, `VES-WS-3DP-01`) remain unmodified.

- **Gateway**: `VES-MBTCP-01` (`id: e57e5969-4bde-46b9-a99e-b0a6f2078d77`, `ip_address: 150.50.170.1`, `protocol: MQTT`)
- **Device**: `VES-MB-3DP-01` (`id: e3f56c0b-2300-4d8e-b10c-d9f23773e303`, `device_category: INDUSTRIAL`, `management_method: GATEWAY_MANAGED`, `connectivity_protocol: MODBUS_TCP`, `gateway_transport_protocol: MQTT`)
- **Credentials (Separated)**:
  - HTTP `X-Device-Key`: `key_id: lPUOLegdpAnFqPlT` (stored hashed in `device_credentials`; prior exposed key revoked)
  - MQTTS Broker (`8883`): username `e3f56c0b-2300-4d8e-b10c-d9f23773e303` with a separate MQTT password stored hashed in `/mosquitto/config/passwords` (independent of the HTTP `X-Device-Key`)
- **Modbus TCP Server Target**: `150.50.170.1:502`, `unit_id: 1`, `function_code: 3`, `polling_interval_sec: 5`
- **Sensors & Register Mappings**:
  - `NOZZLE_TEMP` (`°C`): `unit_id=1`, `fc=3`, `address=0`, `offset=0`, `count=1`, `uint16`, `scale=0.1`
  - `BED_TEMP` (`°C`): `unit_id=1`, `fc=3`, `address=1`, `offset=0`, `count=1`, `uint16`, `scale=0.1`
  - `POWER` (`W`): `unit_id=1`, `fc=3`, `address=2`, `offset=0`, `count=2`, `float32`, `scale=1.0`
  - `PRINT_PROGRESS` (`%`): `unit_id=1`, `fc=3`, `address=4`, `offset=0`, `count=1`, `uint16`, `scale=0.1`

---

## 5. Admin Verification Endpoints (JWT)

- `GET /api/v1/devices/{device_id}/industrial-profile`
- `POST /api/v1/devices/{device_id}/verify-southbound` (probes Modbus TCP directly without creating telemetry records)
- `GET /api/v1/devices/{device_id}/protocol-runtime`
