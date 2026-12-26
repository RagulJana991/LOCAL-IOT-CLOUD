"""
app/modules/telemetry/services/telemetry_ingest_service.py

Shared authenticated telemetry ingestion, idempotency, heartbeat, and runtime
metrics service across HTTP, CoAP, WebSocket, and MQTT adapters.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
from typing import Any, Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.database.redis import get_redis_client
from app.modules.devices.models.device import Device
from app.modules.gateways.models.gateway import Gateway
from app.modules.gateways.services.connection_verifier import (
    ACTIVE_ADMIN_STATUSES,
    record_gateway_activity,
    record_gateway_auth_failure,
)
from app.modules.licensing.services.telemetry_limiter import check_telemetry_limits
from app.modules.telemetry.services.payload_validator import PayloadValidator
from app.modules.telemetry.services.queue_manager import QueueManager
from app.modules.telemetry.services.telemetry_authorizer import TelemetryAuthorizer

logger = logging.getLogger(__name__)

DEDUP_TTL_SECONDS = 86400
METRICS_TTL_SECONDS = 30 * 86400
FAILED_READ_QUALITIES = {"BAD", "ERROR", "FAULT", "TIMEOUT", "UNCERTAIN"}
FAILED_READ_STATES = {"OFFLINE", "ERROR", "FAILED", "TIMEOUT"}
VALID_SOUTHBOUND_STATES = {"ONLINE", "OFFLINE", "ERROR", "TIMEOUT", "DEGRADED", "AWAITING_READ", "DISABLED", "NOT_CONFIGURED"}


@dataclass
class TelemetryIngestOutcome:
    status: str
    message: str
    device_id: str
    sensor_code: str
    event_id: str
    stream_id: Optional[str]
    timestamp: datetime
    enqueued: bool = True
    downstream_persisted: bool = False
    duplicate: bool = False


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_naive(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _to_naive_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _decode_redis_map(raw_map: dict[Any, Any] | None) -> dict[str, str]:
    decoded: dict[str, str] = {}
    if not isinstance(raw_map, dict):
        return decoded
    for k, v in raw_map.items():
        ks = k.decode("utf-8") if isinstance(k, bytes) else str(k)
        vs = v.decode("utf-8") if isinstance(v, bytes) else str(v)
        decoded[ks] = vs
    return decoded


class TelemetryIngestService:
    """Unified telemetry ingestion pipeline shared by HTTP, CoAP, and WebSocket."""

    @staticmethod
    def ensure_device_and_gateway_active(db: Session, device: Device, *, source: str) -> Gateway:
        if not device.is_active or (device.status or "").upper() not in ACTIVE_ADMIN_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Device '{device.code}' is inactive or disabled (status={device.status}).",
            )

        gateway = db.get(Gateway, device.gateway_id)
        if not gateway or not gateway.is_active or (gateway.status or "").upper() not in ACTIVE_ADMIN_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Parent gateway is inactive or disabled.",
            )
        return gateway

    @staticmethod
    def record_device_error(
        device_id: str | None,
        *,
        source: str,
        error: str,
        gateway_id: str | None = None,
        is_auth_error: bool = False,
    ) -> None:
        now_iso = _utc_now().isoformat()
        if gateway_id and is_auth_error:
            try:
                record_gateway_auth_failure(
                    gateway_id,
                    source.upper(),
                    reason=error[:500],
                    device_id=device_id,
                )
            except Exception:
                pass
        if not device_id:
            return
        try:
            r = get_redis_client()
            key = f"localiot:device:{device_id}:metrics"
            r.hincrby(key, "error_count", 1)
            r.hincrby(key, f"errors_{source.upper()}", 1)
            r.hset(
                key,
                mapping={
                    "last_error": str(error)[:500],
                    "last_error_at": now_iso,
                    "last_error_protocol": source.upper(),
                },
            )
            r.expire(key, METRICS_TTL_SECONDS)
        except Exception as exc:
            logger.debug(f"Could not record device error metrics for {device_id}: {exc}")

    @staticmethod
    def _record_success_metrics(
        device_id: str,
        *,
        source: str,
        duplicate: bool = False,
        timestamp_iso: str,
    ) -> None:
        try:
            r = get_redis_client()
            key = f"localiot:device:{device_id}:metrics"
            if duplicate:
                r.hincrby(key, "duplicate_count", 1)
            else:
                r.hincrby(key, "messages_received", 1)
                r.hincrby(key, f"messages_{source.upper()}", 1)
            r.hset(
                key,
                mapping={
                    "last_message_at": timestamp_iso,
                    "last_protocol": source.upper(),
                },
            )
            r.expire(key, METRICS_TTL_SECONDS)
        except Exception as exc:
            logger.debug(f"Could not record device metrics for {device_id}: {exc}")

    @staticmethod
    def is_failed_industrial_read(
        *,
        value: Any = None,
        read_ok: bool | None = None,
        quality: str | None = None,
        status_str: str | None = None,
    ) -> tuple[bool, str | None]:
        if read_ok is False:
            return True, "Industrial read failed (read_ok=false)."
        q = str(quality or "").strip().upper()
        if q in FAILED_READ_QUALITIES:
            return True, f"Industrial read rejected due to quality='{q}'."
        st = str(status_str or "").strip().upper()
        if st in FAILED_READ_STATES:
            return True, f"Industrial read rejected due to status='{st}'."
        if value is None:
            return True, "Industrial read has null value."
        return False, None

    @classmethod
    def record_southbound_status(
        cls,
        db: Session,
        device: Device,
        *,
        southbound_protocol: str | None = None,
        state: str = "ONLINE",
        read_ok: bool = True,
        host: str | None = None,
        port: int | None = None,
        unit_id: int | None = None,
        error: str | None = None,
        latency_ms: float | None = None,
        successful_reads: int | None = None,
        failed_reads: int | None = None,
        timestamp: datetime | None = None,
        advance_northbound: bool = True,
        uplink_protocol: str | None = None,
    ) -> dict[str, Any]:
        gateway = cls.ensure_device_and_gateway_active(db, device, source=uplink_protocol or "MQTT")
        now_utc = timestamp or _utc_now()
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=timezone.utc)
        else:
            now_utc = now_utc.astimezone(timezone.utc)
        now_naive = _utc_naive(now_utc)

        sb_proto = (southbound_protocol or device.connectivity_protocol or "MODBUS_TCP").upper()
        nb_proto = (uplink_protocol or device.gateway_transport_protocol or gateway.protocol or "MQTT").upper()

        norm_state = str(state or ("ONLINE" if read_ok else "ERROR")).strip().upper()
        if norm_state not in VALID_SOUTHBOUND_STATES:
            norm_state = "ONLINE" if read_ok else "ERROR"
        if not read_ok and norm_state == "ONLINE":
            norm_state = "ERROR"

        if advance_northbound:
            gw_last = _to_naive_utc(gateway.last_seen)
            if gw_last is None or gw_last < now_naive:
                gateway.last_seen = now_naive
            # Only advance device.last_seen when the southbound equipment read actually succeeded
            if read_ok and norm_state == "ONLINE":
                dev_last = _to_naive_utc(device.last_seen)
                if dev_last is None or dev_last < now_naive:
                    device.last_seen = now_naive
            db.commit()

            record_gateway_activity(
                gateway.id,
                nb_proto,
                device_id=device.id,
                event_type="southbound_status",
                scope="gateway",
                timestamp=now_utc,
            )

        try:
            r = get_redis_client()
            sb_key = f"localiot:device:{device.id}:southbound"
            mapping: dict[str, str] = {
                "protocol": sb_proto,
                "state": norm_state,
                "updated_at": now_utc.isoformat(),
            }
            if host is not None:
                mapping["host"] = str(host)[:255]
            if port is not None:
                mapping["port"] = str(int(port))
            if unit_id is not None:
                mapping["unit_id"] = str(int(unit_id))
            if latency_ms is not None:
                mapping["latency_ms"] = str(round(float(latency_ms), 2))

            if read_ok and norm_state == "ONLINE":
                mapping["last_success_at"] = now_utc.isoformat()
                mapping["last_error"] = ""
                if successful_reads is not None:
                    mapping["successful_reads"] = str(int(successful_reads))
                else:
                    r.hincrby(sb_key, "successful_reads", 1)
            else:
                mapping["last_failure_at"] = now_utc.isoformat()
                if error:
                    mapping["last_error"] = str(error)[:500]
                if failed_reads is not None:
                    mapping["failed_reads"] = str(int(failed_reads))
                else:
                    r.hincrby(sb_key, "failed_reads", 1)
                cls.record_device_error(
                    device.id,
                    source=sb_proto,
                    error=error or f"Southbound {sb_proto} read failed ({norm_state}).",
                    gateway_id=gateway.id,
                    is_auth_error=False,
                )

            if successful_reads is not None:
                mapping["successful_reads"] = str(int(successful_reads))
            if failed_reads is not None:
                mapping["failed_reads"] = str(int(failed_reads))

            r.hset(sb_key, mapping=mapping)
            r.expire(sb_key, METRICS_TTL_SECONDS)
        except Exception as exc:
            logger.debug(f"Could not store southbound status for device {device.id}: {exc}")

        return {
            "device_id": str(device.id),
            "southbound_protocol": sb_proto,
            "southbound_state": norm_state,
            "northbound_protocol": nb_proto,
            "timestamp": now_utc,
        }

    @staticmethod
    def get_southbound_status(device_id: str) -> dict[str, Any]:
        try:
            r = get_redis_client()
            raw = _decode_redis_map(r.hgetall(f"localiot:device:{device_id}:southbound"))
        except Exception:
            raw = {}

        def _opt_int(key: str) -> int | None:
            if key not in raw or raw[key] == "":
                return None
            try:
                return int(raw[key])
            except (TypeError, ValueError):
                return None

        def _opt_float(key: str) -> float | None:
            if key not in raw or raw[key] == "":
                return None
            try:
                return float(raw[key])
            except (TypeError, ValueError):
                return None

        return {
            "protocol": raw.get("protocol") or None,
            "state": raw.get("state") or None,
            "host": raw.get("host") or None,
            "port": _opt_int("port"),
            "unit_id": _opt_int("unit_id"),
            "successful_reads": _opt_int("successful_reads") or 0,
            "failed_reads": _opt_int("failed_reads") or 0,
            "last_success_at": raw.get("last_success_at") or None,
            "last_failure_at": raw.get("last_failure_at") or None,
            "last_error": raw.get("last_error") or None,
            "latency_ms": _opt_float("latency_ms"),
            "updated_at": raw.get("updated_at") or None,
        }

    @classmethod
    def ingest_device_telemetry(
        cls,
        db: Session,
        device: Device,
        *,
        sensor_code: str,
        value: Any,
        timestamp: datetime | str | None = None,
        event_id: str | None = None,
        source: str = "HTTP",
        read_ok: bool | None = None,
        quality: str | None = None,
    ) -> TelemetryIngestOutcome:
        proto = source.upper()
        try:
            gateway = cls.ensure_device_and_gateway_active(db, device, source=proto)
            failed, fail_reason = cls.is_failed_industrial_read(
                value=value,
                read_ok=read_ok,
                quality=quality,
            )
            if failed:
                if (device.connectivity_protocol or "").upper() in {"MODBUS_TCP", "MODBUS_RTU", "OPC_UA"} or (
                    device.management_method or ""
                ).upper() == "GATEWAY_MANAGED":
                    cls.record_southbound_status(
                        db,
                        device,
                        southbound_protocol=device.connectivity_protocol,
                        state="ERROR",
                        read_ok=False,
                        error=fail_reason,
                        advance_northbound=True,
                        uplink_protocol=proto,
                    )
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=fail_reason or "Failed industrial read rejected.",
                )

            sensor = TelemetryAuthorizer.get_sensor(db, device, sensor_code)

            redis_client = get_redis_client()
            if not check_telemetry_limits(redis_client):
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Telemetry rate limit or storage limit exceeded for the current license.",
                )

            sample_ts_str: Optional[str] = None
            if isinstance(timestamp, datetime):
                dt = timestamp.replace(tzinfo=timezone.utc) if timestamp.tzinfo is None else timestamp.astimezone(timezone.utc)
                sample_ts_str = dt.isoformat()
            elif isinstance(timestamp, str) and timestamp.strip():
                sample_ts_str = timestamp.strip()

            client_supplied_event_id = event_id.strip() if isinstance(event_id, str) and event_id.strip() else None
            effective_event_id = client_supplied_event_id or str(uuid.uuid4())

            raw_payload = {
                "device": device.id,
                "sensor": sensor.code,
                "value": value,
                "timestamp": sample_ts_str or _utc_now().isoformat(),
                "event_id": effective_event_id,
            }

            try:
                validated = PayloadValidator.validate(raw_payload)
            except ValueError as val_err:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=str(val_err),
                ) from val_err

            resolved_ts_str = validated["timestamp"] or _utc_now().isoformat()
            resolved_dt = datetime.fromisoformat(resolved_ts_str.replace("Z", "+00:00"))
            if resolved_dt.tzinfo is None:
                resolved_dt = resolved_dt.replace(tzinfo=timezone.utc)

            # Idempotency check when the edge provides a stable event_id
            dedup_key = (
                f"localiot:telemetry:dedup:{device.id}:{client_supplied_event_id}"
                if client_supplied_event_id
                else None
            )
            if dedup_key is not None:
                acquired = redis_client.set(dedup_key, "pending", nx=True, ex=DEDUP_TTL_SECONDS)
                if acquired is None or acquired is False:
                    existing_stream_id = redis_client.get(dedup_key)
                    if isinstance(existing_stream_id, bytes):
                        existing_stream_id = existing_stream_id.decode("utf-8")
                    if existing_stream_id in (None, "pending"):
                        existing_stream_id = None
                    cls._record_success_metrics(
                        device.id,
                        source=proto,
                        duplicate=True,
                        timestamp_iso=_utc_now().isoformat(),
                    )
                    record_gateway_activity(
                        gateway.id,
                        proto,
                        device_id=device.id,
                        event_type="telemetry_duplicate",
                        scope="device",
                    )
                    return TelemetryIngestOutcome(
                        status="Accepted",
                        message="Duplicate telemetry event already accepted (idempotent).",
                        device_id=device.id,
                        sensor_code=sensor.code,
                        event_id=effective_event_id,
                        stream_id=str(existing_stream_id) if existing_stream_id else None,
                        timestamp=resolved_dt,
                        enqueued=True,
                        downstream_persisted=False,
                        duplicate=True,
                    )

            envelope = {
                "event_id": effective_event_id,
                "payload": validated,
                "gateway_ctx": gateway.id,
                "source": proto,
            }

            try:
                stream_id = QueueManager.enqueue(envelope)
            except Exception:
                if dedup_key is not None:
                    try:
                        redis_client.delete(dedup_key)
                    except Exception:
                        pass
                raise

            if dedup_key is not None:
                try:
                    redis_client.setex(dedup_key, DEDUP_TTL_SECONDS, str(stream_id))
                except Exception:
                    pass

            record_gateway_activity(
                gateway.id,
                proto,
                device_id=device.id,
                event_type="telemetry",
                scope="device",
            )
            cls._record_success_metrics(
                device.id,
                source=proto,
                duplicate=False,
                timestamp_iso=_utc_now().isoformat(),
            )
            if (device.connectivity_protocol or "").upper() in {"MODBUS_TCP", "MODBUS_RTU", "OPC_UA"} or (
                device.management_method or ""
            ).upper() == "GATEWAY_MANAGED":
                cls.record_southbound_status(
                    db,
                    device,
                    southbound_protocol=device.connectivity_protocol,
                    state="ONLINE",
                    read_ok=True,
                    advance_northbound=False,
                    uplink_protocol=proto,
                )

            return TelemetryIngestOutcome(
                status="Accepted",
                message="Telemetry enqueued for downstream processing.",
                device_id=device.id,
                sensor_code=sensor.code,
                event_id=effective_event_id,
                stream_id=stream_id,
                timestamp=resolved_dt,
                enqueued=True,
                downstream_persisted=False,
                duplicate=False,
            )
        except HTTPException as exc:
            cls.record_device_error(
                device.id,
                source=proto,
                error=str(exc.detail),
                gateway_id=device.gateway_id,
                is_auth_error=exc.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
            )
            raise
        except Exception as exc:
            cls.record_device_error(
                device.id,
                source=proto,
                error=str(exc),
                gateway_id=device.gateway_id,
            )
            raise

    @classmethod
    def record_device_heartbeat(
        cls,
        db: Session,
        device: Device,
        *,
        source: str,
        edge_stats: dict[str, Any] | None = None,
    ) -> datetime:
        proto = source.upper()
        gateway = cls.ensure_device_and_gateway_active(db, device, source=proto)
        now_utc = _utc_now()
        now_naive = _utc_naive(now_utc)

        dev_last = _to_naive_utc(device.last_seen)
        if dev_last is None or dev_last < now_naive:
            device.last_seen = now_naive

        gw_last = _to_naive_utc(gateway.last_seen)
        if gw_last is None or gw_last < now_naive:
            gateway.last_seen = now_naive

        db.commit()

        record_gateway_activity(
            gateway.id,
            proto,
            device_id=device.id,
            event_type="heartbeat",
            scope="device",
            timestamp=now_utc,
        )

        try:
            r = get_redis_client()
            key = f"localiot:device:{device.id}:metrics"
            mapping: dict[str, str] = {
                "last_heartbeat_at": now_utc.isoformat(),
                "last_protocol": proto,
            }
            if isinstance(edge_stats, dict):
                if edge_stats.get("offline_queue_depth") is not None:
                    mapping["edge_offline_queue_depth"] = str(int(edge_stats["offline_queue_depth"]))
                if edge_stats.get("retransmissions") is not None:
                    mapping["edge_retransmissions"] = str(int(edge_stats["retransmissions"]))
                if edge_stats.get("error_count") is not None:
                    mapping["edge_error_count"] = str(int(edge_stats["error_count"]))
                if edge_stats.get("messages_sent") is not None:
                    mapping["edge_messages_sent"] = str(int(edge_stats["messages_sent"]))
                if edge_stats.get("adapter_state"):
                    mapping["edge_adapter_state"] = str(edge_stats["adapter_state"])[:40]
                if edge_stats.get("last_error"):
                    mapping["edge_last_error"] = str(edge_stats["last_error"])[:500]
                mapping["edge_reported_at"] = now_utc.isoformat()
            r.hset(key, mapping=mapping)
            r.expire(key, METRICS_TTL_SECONDS)
        except Exception as exc:
            logger.debug(f"Could not store heartbeat metrics for device {device.id}: {exc}")

        return now_utc

    @staticmethod
    def get_device_runtime_metrics(device_id: str) -> dict[str, Any]:
        try:
            r = get_redis_client()
            raw = _decode_redis_map(r.hgetall(f"localiot:device:{device_id}:metrics"))
        except Exception:
            raw = {}

        def _int(key: str, default: int = 0) -> int:
            try:
                return int(raw[key]) if key in raw else default
            except (TypeError, ValueError):
                return default

        def _opt_int(key: str) -> int | None:
            if key not in raw:
                return None
            try:
                return int(raw[key])
            except (TypeError, ValueError):
                return None

        return {
            "messages_received": _int("messages_received", 0),
            "messages_by_protocol": {
                proto: _int(f"messages_{proto}", 0)
                for proto in ("MQTT", "HTTP", "COAP", "WEBSOCKET")
            },
            "duplicate_count": _int("duplicate_count", 0),
            "error_count": _int("error_count", 0),
            "last_error": raw.get("last_error"),
            "last_error_at": raw.get("last_error_at"),
            "last_error_protocol": raw.get("last_error_protocol"),
            "last_message_at": raw.get("last_message_at"),
            "last_heartbeat_at": raw.get("last_heartbeat_at"),
            "last_protocol": raw.get("last_protocol"),
            "edge_offline_queue_depth": _opt_int("edge_offline_queue_depth"),
            "edge_retransmissions": _opt_int("edge_retransmissions"),
            "edge_error_count": _opt_int("edge_error_count"),
            "edge_messages_sent": _opt_int("edge_messages_sent"),
            "edge_adapter_state": raw.get("edge_adapter_state"),
            "edge_last_error": raw.get("edge_last_error"),
            "edge_reported_at": raw.get("edge_reported_at"),
        }
