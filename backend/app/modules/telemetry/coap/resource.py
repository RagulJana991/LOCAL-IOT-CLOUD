"""
app/modules/telemetry/coap/resource.py

Authenticated CoAP resources for telemetry ingestion, heartbeat, and health.
Distinguishes CoAP transport ACKs (CON/NON) from application-level acceptance
returned in the CoAP response code and JSON payload.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from aiocoap import Code, Message, resource
from fastapi import HTTPException

from app.database.session import SessionLocal
from app.modules.devices.models.device import Device
from app.modules.telemetry.services.coap_session_service import (
    CoapAuthError,
    CoapSessionService,
)
from app.modules.telemetry.services.telemetry_ingest_service import TelemetryIngestService

logger = logging.getLogger(__name__)

CONTENT_FORMAT_JSON = 50


def _json_message(code: Code, body: dict[str, Any]) -> Message:
    return Message(
        code=code,
        content_format=CONTENT_FORMAT_JSON,
        payload=json.dumps(body, default=str).encode("utf-8"),
    )


def _http_status_to_coap_code(status_code: int) -> Code:
    if status_code == 401:
        return Code.UNAUTHORIZED
    if status_code == 403:
        return Code.FORBIDDEN
    if status_code == 404:
        return Code.NOT_FOUND
    if status_code in (400, 422):
        return Code.BAD_REQUEST
    if status_code == 429:
        return Code.SERVICE_UNAVAILABLE
    return Code.INTERNAL_SERVER_ERROR


def _auth_code_to_coap_code(code_name: str) -> Code:
    if code_name == "FORBIDDEN":
        return Code.FORBIDDEN
    if code_name == "BAD_REQUEST":
        return Code.BAD_REQUEST
    return Code.UNAUTHORIZED


def _handle_coap_telemetry_sync(raw_bytes: bytes, *, is_dtls: bool) -> tuple[Code, dict[str, Any]]:
    try:
        session_data, payload = CoapSessionService.verify_and_unwrap(raw_bytes, is_dtls=is_dtls)
    except CoapAuthError as auth_err:
        TelemetryIngestService.record_device_error(
            auth_err.device_id,
            source="COAP",
            error=auth_err.message,
            gateway_id=auth_err.gateway_id,
            is_auth_error=(auth_err.code_name in {"UNAUTHORIZED", "FORBIDDEN"}),
        )
        return _auth_code_to_coap_code(auth_err.code_name), {
            "status": "Rejected",
            "error": auth_err.message,
            "retryable": False,
        }

    device_id = str(session_data["device_id"])
    claimed_device_id = payload.get("device_id") or payload.get("device")
    if claimed_device_id and str(claimed_device_id) != device_id:
        TelemetryIngestService.record_device_error(
            device_id,
            source="COAP",
            error=f"Payload device '{claimed_device_id}' does not match CoAP session device '{device_id}'.",
            gateway_id=session_data.get("gateway_id"),
            is_auth_error=True,
        )
        return Code.FORBIDDEN, {
            "status": "Rejected",
            "error": "CoAP session is not authorized for the specified device.",
            "retryable": False,
        }

    sensor_code = payload.get("sensor")
    if not isinstance(sensor_code, str) or not sensor_code.strip() or "value" not in payload or payload["value"] is None:
        TelemetryIngestService.record_device_error(
            device_id,
            source="COAP",
            error="CoAP telemetry payload requires 'sensor' and 'value'.",
            gateway_id=session_data.get("gateway_id"),
        )
        return Code.BAD_REQUEST, {
            "status": "Rejected",
            "error": "CoAP telemetry payload requires non-empty 'sensor' and 'value'.",
            "retryable": False,
        }

    db = SessionLocal()
    try:
        device = db.get(Device, device_id)
        if not device:
            return Code.UNAUTHORIZED, {
                "status": "Rejected",
                "error": "Device not found for CoAP session.",
                "retryable": False,
            }

        outcome = TelemetryIngestService.ingest_device_telemetry(
            db,
            device,
            sensor_code=sensor_code.strip(),
            value=payload["value"],
            timestamp=payload.get("timestamp"),
            event_id=payload.get("event_id"),
            source="COAP",
        )
        return Code.CHANGED, {
            "status": outcome.status,
            "message": outcome.message,
            "enqueued": outcome.enqueued,
            "downstream_persisted": outcome.downstream_persisted,
            "duplicate": outcome.duplicate,
            "device_id": outcome.device_id,
            "sensor_code": outcome.sensor_code,
            "event_id": outcome.event_id,
            "stream_id": outcome.stream_id,
            "timestamp": outcome.timestamp.isoformat(),
            "transport_ack": "coap_changed_2_04",
        }
    except HTTPException as exc:
        return _http_status_to_coap_code(exc.status_code), {
            "status": "Rejected",
            "error": str(exc.detail),
            "retryable": exc.status_code in (429, 500, 503),
            "event_id": payload.get("event_id"),
        }
    except Exception as exc:
        logger.exception(f"Unexpected CoAP telemetry processing error: {exc}")
        TelemetryIngestService.record_device_error(
            device_id,
            source="COAP",
            error=str(exc),
            gateway_id=session_data.get("gateway_id"),
        )
        return Code.INTERNAL_SERVER_ERROR, {
            "status": "Error",
            "error": "Internal CoAP telemetry ingestion error.",
            "retryable": True,
            "event_id": payload.get("event_id"),
        }
    finally:
        db.close()


def _handle_coap_heartbeat_sync(raw_bytes: bytes, *, is_dtls: bool) -> tuple[Code, dict[str, Any]]:
    try:
        session_data, payload = CoapSessionService.verify_and_unwrap(raw_bytes, is_dtls=is_dtls)
    except CoapAuthError as auth_err:
        return _auth_code_to_coap_code(auth_err.code_name), {
            "status": "Rejected",
            "error": auth_err.message,
        }

    device_id = str(session_data["device_id"])
    db = SessionLocal()
    try:
        device = db.get(Device, device_id)
        if not device:
            return Code.UNAUTHORIZED, {"status": "Rejected", "error": "Device not found."}
        ts = TelemetryIngestService.record_device_heartbeat(
            db,
            device,
            source="COAP",
            edge_stats=payload,
        )
        return Code.CHANGED, {
            "status": "ok",
            "device_id": device.id,
            "protocol": "COAP",
            "timestamp": ts.isoformat(),
        }
    except HTTPException as exc:
        return _http_status_to_coap_code(exc.status_code), {
            "status": "Rejected",
            "error": str(exc.detail),
        }
    finally:
        db.close()


class TelemetryResource(resource.Resource):
    async def render_post(self, request: Message) -> Message:
        is_dtls = getattr(getattr(request, "remote", None), "scheme", "coap") == "coaps"
        code, body = await asyncio.to_thread(_handle_coap_telemetry_sync, bytes(request.payload or b""), is_dtls=is_dtls)
        return _json_message(code, body)


class HeartbeatResource(resource.Resource):
    async def render_post(self, request: Message) -> Message:
        is_dtls = getattr(getattr(request, "remote", None), "scheme", "coap") == "coaps"
        code, body = await asyncio.to_thread(_handle_coap_heartbeat_sync, bytes(request.payload or b""), is_dtls=is_dtls)
        return _json_message(code, body)


class HealthResource(resource.Resource):
    async def render_get(self, request: Message) -> Message:
        return _json_message(
            Code.CONTENT,
            {
                "status": "ok",
                "service": "coap-worker",
                "endpoints": ["/telemetry", "/heartbeat", "/health"],
            },
        )
