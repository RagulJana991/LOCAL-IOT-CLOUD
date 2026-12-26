# Phase 4 Northbound Protocol Contracts (PC1 LocalIoTCloud Server)

This document defines the exact PC1 (`150.50.170.2`) ingestion, authentication, acknowledgement, and runtime reporting interfaces for PC2 (Virtual Edge Simulator, `150.50.170.1`).

---

## 1. Phase 4A — HTTPS Telemetry & Heartbeat

### Telemetry Ingestion
- **Endpoint**: `POST https://150.50.170.2/api/v1/devices/{device_id}/telemetry`
- **TLS**: CA certificate `deployment/certificates/ca/localiot-ca.crt`
- **Auth Header**: `X-Device-Key: liot_dvc_<key_id>.<secret>`
- **Request Body**:
  ```json
  {
    "sensor": "NOZZLE_TEMP",
    "value": 215.4,
    "timestamp": "2026-12-17T08:30:00Z",
    "event_id": "evt-uuid-or-deterministic-sample-id"
  }
  ```
- **Responses**:
  - `202 Accepted` (enqueued to Redis Stream; `downstream_persisted` is `false` because InfluxDB write is asynchronous via `telemetry-worker`):
    ```json
    {
      "status": "Accepted",
      "message": "Telemetry enqueued for downstream processing.",
      "device_id": "<device_id>",
      "sensor_code": "NOZZLE_TEMP",
      "event_id": "evt-uuid-or-deterministic-sample-id",
      "stream_id": "1734424200000-0",
      "timestamp": "2026-12-17T08:30:00+00:00",
      "enqueued": true,
      "downstream_persisted": false,
      "duplicate": false
    }
    ```
  - Retrying with the same `event_id` returns `202 Accepted` with `"duplicate": true` without re-enqueuing duplicates.
  - `401` / `403`: invalid, revoked, device-mismatched, or inactive credential/device (non-retryable).
  - `404` / `422`: unknown sensor or malformed payload (non-retryable).
  - `429`: license rate/storage limit exceeded (retryable with backoff).

### HTTP Heartbeat & Edge Metrics
- **Endpoint**: `POST https://150.50.170.2/api/v1/devices/{device_id}/heartbeat`
- **Auth Header**: `X-Device-Key: liot_dvc_<key_id>.<secret>`
- **Request Body (optional edge stats)**:
  ```json
  {
    "protocol": "HTTP",
    "adapter_state": "CONNECTED",
    "offline_queue_depth": 0,
    "retransmissions": 1,
    "error_count": 0,
    "messages_sent": 42
  }
  ```

---

## 2. Phase 4B — Authenticated CoAP (UDP 5683)

Reusable `X-Device-Key` credentials **must never** be sent over unprotected UDP. PC1 rejects any CoAP payload containing `api_key`, `x_device_key`, `password`, `secret`, or `liot_dvc_*` with `4.03 Forbidden`.

### Step 1: Bootstrap Ephemeral Session over HTTPS
- **Endpoint**: `POST https://150.50.170.2/api/v1/devices/{device_id}/coap-session`
- **Auth Header**: `X-Device-Key: liot_dvc_<key_id>.<secret>`
- **Response (`201 Created`)**:
  ```json
  {
    "session_id": "coapsess_...",
    "session_key": "<base64url 32-byte key>",
    "device_id": "<device_id>",
    "gateway_id": "<gateway_id>",
    "expires_in": 3600,
    "expires_at": "...",
    "coap_port": 5683,
    "resource_uri": "/telemetry",
    "heartbeat_uri": "/heartbeat",
    "auth_modes": ["hmac-sha256", "aes-256-gcm"],
    "dtls_supported": false
  }
  ```

### Step 2: Send CoAP `POST coap://150.50.170.2:5683/telemetry` (or `/heartbeat`)
- **Mode A (`session_hmac` — HMAC-SHA256)**:
  ```json
  {
    "session_id": "coapsess_...",
    "ts": 1797495782,
    "nonce": "unique-nonce-per-request",
    "payload": "{\"sensor\":\"NOZZLE_TEMP\",\"value\":215.4,\"timestamp\":\"2026-12-17T08:30:00Z\",\"event_id\":\"evt-1\"}",
    "sig": "<hex HMAC-SHA256(base64url_decode(session_key), f'{session_id}.{ts}.{nonce}.{payload}')>"
  }
  ```
- **Mode B (`session_aead` — AES-256-GCM)**:
  ```json
  {
    "session_id": "coapsess_...",
    "ts": 1797495782,
    "nonce": "unique-nonce-per-request",
    "iv": "<base64url 12-byte IV>",
    "ciphertext": "<base64url AESGCM(key).encrypt(iv, utf8_json_payload, aad=f'{session_id}.{ts}.{nonce}')>"
  }
  ```
- **Application-Level Acceptance vs Transport ACK**:
  - CoAP CON transport ACK confirms UDP delivery only.
  - Application acceptance is confirmed ONLY by CoAP response `2.04 Changed` with JSON body `"status": "Accepted"`, `"enqueued": true`, `"downstream_persisted": false`.
  - CoAP `4.01` / `4.03` / `4.00` / `4.04` indicate rejection (invalid session/signature/replay, plaintext credential violation, malformed payload, unknown sensor).

---

## 3. Phase 4C — Device WebSocket Ingestion (`WSS 443`)

Device ingestion uses a dedicated endpoint separate from user dashboard streams (`/ws/telemetry/{sensor_id}` and `/devices/{device_id}/telemetry/stream`).

### Authentication Options
1. **Recommended (`ticket`)**: Obtain a one-time 30s device ticket over HTTPS:
   - `POST https://150.50.170.2/api/v1/devices/{device_id}/ws-ticket` with `X-Device-Key`
   - Connect to `wss://150.50.170.2/api/v1/telemetry/ws/devices/{device_id}?ticket=<ticket>`
2. **Header (`api_key_header`)**:
   - Connect to `wss://150.50.170.2/api/v1/telemetry/ws/devices/{device_id}` with header `X-Device-Key: liot_dvc_<key_id>.<secret>`

Raw credentials in query params (`?api_key=`, `?key=`) are rejected (`4401`). User dashboard tickets are rejected.

### Frame Protocol
- **On connect**: Server sends `{"type": "connected", "session_id": "...", "device_id": "...", "server_time": "..."}`.
- **Telemetry**:
  - Client -> Server: `{"type": "telemetry", "sensor": "NOZZLE_TEMP", "value": 215.4, "timestamp": "...", "event_id": "..."}`
  - Server -> Client: `{"type": "telemetry_ack", "status": "Accepted", "enqueued": true, "downstream_persisted": false, "duplicate": false, "device_id": "...", "sensor_code": "NOZZLE_TEMP", "event_id": "...", "stream_id": "...", "timestamp": "..."}`
- **Heartbeat**:
  - Client -> Server: `{"type": "heartbeat", "seq": 1, "stats": {"offline_queue_depth": 0, "retransmissions": 0, "error_count": 0, "adapter_state": "CONNECTED"}}`
  - Server -> Client: `{"type": "heartbeat_ack", "status": "ok", "device_id": "...", "seq": 1, "server_time": "..."}`

