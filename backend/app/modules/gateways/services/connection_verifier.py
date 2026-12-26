"""
app/modules/gateways/services/connection_verifier.py

Protocol-aware Gateway Connection Verification Service for LocalIoTCloud.

Separates pre-save configuration validation (`verify_pre_save_gateway_config`)
from saved gateway live connectivity verification (`verify_saved_gateway`).

Standardized connection states:
  - ONLINE: Authenticated communication or protocol-level exchange verified
  - OFFLINE: Previously connected, but no longer responding / timed out
  - AWAITING_HEARTBEAT: Registered, no authenticated communication received yet
  - NOT_CONFIGURED: Required protocol connection settings missing
  - AUTH_FAILED: Gateway or associated device authentication rejected
  - NOT_SUPPORTED: Protocol verification dependencies/drivers not available
  - DISABLED: Gateway administrative lifecycle status is inactive/suspended/expired
  - INVALID_INPUT: Invalid input format or unauthorized target endpoint
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import importlib
import ipaddress
import json
import logging
import os
import re
import socket
import struct
import subprocess
import time
from typing import Any, Callable
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config.settings import settings
from app.database.redis import get_redis_client
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_credential import DeviceCredential
from app.modules.gateways.models.gateway import Gateway
from app.modules.gateways.schemas.gateway import (
    GatewayVerifyRequest,
    GatewayVerifyResponse,
)

logger = logging.getLogger(__name__)

ACTIVE_ADMIN_STATUSES = {"ACTIVE", "TRIAL"}
GATEWAY_ACTIVITY_TTL_SECONDS = 30 * 24 * 3600  # 30 days
DEFAULT_HEARTBEAT_WINDOW_SECONDS = 300
MAX_PROBE_TIMEOUT_SECONDS = 5.0

PROTOCOL_DEFAULT_PORTS: dict[str, int] = {
    "COAP": 5683,
    "WEBSOCKET": 8083,
    "MODBUS": 502,
    "MODBUS_TCP": 502,
    "OPC_UA": 4840,
}

MODBUS_EXCEPTIONS: dict[int, str] = {
    0x01: "Illegal Function",
    0x02: "Illegal Data Address",
    0x03: "Illegal Data Value",
    0x04: "Server Device Failure",
    0x05: "Acknowledge",
    0x06: "Server Device Busy",
    0x08: "Memory Parity Error",
    0x0A: "Gateway Path Unavailable",
    0x0B: "Gateway Target Device Failed to Respond",
}

_MAC_NORMALIZE_RE = re.compile(r"[^0-9a-fA-F]")
_SAFE_HOST_RE = re.compile(r"^[a-zA-Z0-9.-]{1,253}$")


def _probe_timeout() -> float:
    return max(0.2, min(float(settings.gateway_verify_timeout_seconds), MAX_PROBE_TIMEOUT_SECONDS))


# ---------------------------------------------------------------------------
# Host authorization, MAC lookup, and formatting helpers
# ---------------------------------------------------------------------------

def normalize_mac(mac: str | None) -> str | None:
    """Normalize a MAC address to lowercase colon-separated pairs (aa:bb:cc:dd:ee:ff)."""
    if not mac:
        return None
    cleaned = _MAC_NORMALIZE_RE.sub("", mac.strip().lower())
    if len(cleaned) != 12:
        return None
    return ":".join(cleaned[i : i + 2] for i in range(0, 12, 2))


def _ip_in_authorized_lab_networks(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if the IP belongs to a configured lab network CIDR."""
    if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
        return False
    for cidr in settings.gateway_allowed_networks:
        try:
            net = ipaddress.ip_network(cidr, strict=False)
            if ip_obj in net:
                return True
        except ValueError:
            continue
    return False


def _validate_target_host(host: str) -> str:
    """
    Validate an IP address or safe hostname and ensure it resolves strictly
    within authorized lab CIDRs (blocks cloud metadata and arbitrary external hosts).
    """
    candidate = host.strip()
    if not candidate:
        raise ValueError("Target host cannot be empty.")

    try:
        ip_obj = ipaddress.ip_address(candidate)
        if not _ip_in_authorized_lab_networks(ip_obj):
            raise ValueError(f"Target IP '{candidate}' is outside authorized lab network CIDRs.")
        return str(ip_obj)
    except ValueError as exc:
        if "outside authorized" in str(exc):
            raise
        if not _SAFE_HOST_RE.match(candidate):
            raise ValueError("Invalid IP address or hostname format.") from exc

    # Resolve safe hostname and verify all resolved addresses belong to authorized lab CIDRs
    try:
        addr_infos = socket.getaddrinfo(candidate, None, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise ValueError(f"Could not resolve hostname '{candidate}': {exc}") from exc

    resolved_ips = []
    for info in addr_infos:
        sockaddr = info[4]
        if sockaddr:
            resolved_ips.append(sockaddr[0])

    if not resolved_ips:
        raise ValueError(f"Hostname '{candidate}' resolved to no addresses.")

    for resolved in resolved_ips:
        ip_obj = ipaddress.ip_address(resolved)
        if not _ip_in_authorized_lab_networks(ip_obj):
            raise ValueError(
                f"Hostname '{candidate}' resolves to '{resolved}', which is outside authorized lab network CIDRs."
            )

    return candidate


def lookup_ip_by_mac(mac_address: str) -> str | None:
    """
    Search the OS ARP/neighbor table for an IP matching the given MAC address.
    Returns the discovered IPv4 address if present and authorized, otherwise None.
    """
    target_mac = normalize_mac(mac_address)
    if not target_mac:
        return None

    for cmd in (["arp", "-a"], ["ip", "neigh", "show"]):
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue

        if not proc.stdout:
            continue

        for line in proc.stdout.splitlines():
            ip_match = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})", line)
            mac_match = re.search(r"([0-9a-fA-F]{2}(?:[:-][0-9a-fA-F]{2}){5})", line)
            if not ip_match or not mac_match:
                continue
            if normalize_mac(mac_match.group(1)) == target_mac:
                candidate_ip = ip_match.group(1)
                try:
                    return _validate_target_host(candidate_ip)
                except ValueError:
                    return None

    return None


def _to_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _format_age(seconds: float) -> str:
    secs = max(0, int(round(seconds)))
    if secs < 60:
        return f"{secs}s"
    if secs < 3600:
        return f"{secs // 60}m {secs % 60}s"
    hours = secs // 3600
    mins = (secs % 3600) // 60
    return f"{hours}h {mins}m"


def _probe_tcp_port(host: str, port: int, timeout: float = 1.0) -> float | None:
    """Attempt a bounded TCP connection to (host, port). Used strictly for broker health checks."""
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return round((time.perf_counter() - start) * 1000.0, 2)
    except OSError:
        return None


def _run_coro(coro_factory: Callable[[], Any]) -> Any:
    """Execute an async coroutine safely whether or not an event loop is already running."""
    timeout_budget = _probe_timeout() + 3.0
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro_factory())

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(lambda: asyncio.run(coro_factory()))
        return future.result(timeout=timeout_budget)


def _format_host_for_url(host: str) -> str:
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def _build_response(
    *,
    protocol: str,
    connected: bool,
    connection_status: str,
    message: str,
    verified_at: datetime,
    gateway: Gateway | None = None,
    verification_strategy: str | None = None,
    last_seen: datetime | None = None,
    details: dict[str, Any] | None = None,
    target_ip: str | None = None,
    discovered_ip: str | None = None,
    mac_address: str | None = None,
    checked_ports: list[int] | None = None,
    reachable_port: int | None = None,
    latency_ms: float | None = None,
    broker_reachable: bool | None = None,
) -> GatewayVerifyResponse:
    admin_status = (gateway.status or "ACTIVE").upper() if gateway is not None else None
    gw_id = str(gateway.id) if gateway is not None else None
    effective_last_seen = _to_utc(last_seen)

    return GatewayVerifyResponse(
        gateway_id=gw_id,
        protocol=protocol,
        connected=connected,
        connection_status=connection_status,
        administrative_status=admin_status,
        status=connection_status,
        last_seen=effective_last_seen,
        message=message,
        verification_strategy=verification_strategy,
        details=details or {},
        target_ip=target_ip,
        discovered_ip=discovered_ip,
        mac_address=mac_address,
        checked_ports=checked_ports or [],
        reachable_port=reachable_port,
        latency_ms=latency_ms,
        broker_reachable=broker_reachable,
        verified_at=verified_at,
    )


def _resolve_endpoint_host(
    payload: GatewayVerifyRequest,
    gateway: Gateway | None,
    verified_at: datetime,
    protocol: str,
) -> tuple[str | None, str | None, str | None, GatewayVerifyResponse | None]:
    """
    Resolve and authorize target host/IP for protocols that actively connect
    to a configured gateway endpoint. For saved gateways, rejects arbitrary
    user-supplied IP overrides that differ from the stored gateway IP.
    """
    stored_ip = gateway.ip_address.strip() if gateway and gateway.ip_address else None
    req_ip = payload.ip_address.strip() if payload.ip_address else None

    if gateway is not None and stored_ip and req_ip and req_ip != stored_ip:
        return None, None, gateway.mac_address, _build_response(
            gateway=gateway,
            protocol=protocol,
            connected=False,
            connection_status="INVALID_INPUT",
            last_seen=gateway.last_seen,
            message=(
                f"Active verification target '{req_ip}' does not match the saved gateway's "
                f"configured IP '{stored_ip}'."
            ),
            verified_at=verified_at,
            verification_strategy="endpoint_authorization",
        )

    raw_ip = stored_ip if gateway is not None and stored_ip else req_ip
    raw_mac = (
        gateway.mac_address.strip()
        if gateway is not None and gateway.mac_address
        else (payload.mac_address.strip() if payload.mac_address else None)
    )
    normalized_mac = normalize_mac(raw_mac)

    if raw_mac and not normalized_mac:
        return None, None, raw_mac, _build_response(
            gateway=gateway,
            protocol=protocol,
            connected=False,
            connection_status="INVALID_INPUT",
            last_seen=gateway.last_seen if gateway else None,
            message="Invalid MAC address format. Expected format like 00:1B:44:11:3A:B7.",
            verified_at=verified_at,
            mac_address=raw_mac,
            verification_strategy="input_validation",
        )

    discovered_ip: str | None = None
    if normalized_mac and not raw_ip:
        discovered_ip = lookup_ip_by_mac(normalized_mac)

    target_ip: str | None = None
    if raw_ip:
        try:
            target_ip = _validate_target_host(raw_ip)
        except ValueError as exc:
            return None, discovered_ip, normalized_mac or raw_mac, _build_response(
                gateway=gateway,
                protocol=protocol,
                connected=False,
                connection_status="INVALID_INPUT",
                last_seen=gateway.last_seen if gateway else None,
                message=str(exc),
                verified_at=verified_at,
                discovered_ip=discovered_ip,
                mac_address=normalized_mac or raw_mac,
                verification_strategy="endpoint_authorization",
            )
    elif discovered_ip:
        target_ip = discovered_ip

    return target_ip, discovered_ip, normalized_mac or raw_mac, None


def _is_gateway_administratively_active(gateway: Gateway) -> bool:
    return bool(gateway.is_active) and (gateway.status or "").upper() in ACTIVE_ADMIN_STATUSES


# ---------------------------------------------------------------------------
# Redis activity, auth-failure, and WebSocket session tracking
# ---------------------------------------------------------------------------

def record_gateway_activity(
    gateway_id: str | None,
    protocol: str,
    *,
    device_id: str | None = None,
    event_type: str = "telemetry",
    scope: str = "device",
    timestamp: datetime | None = None,
) -> None:
    """
    Persist recent authenticated communication metadata in Redis.

    scope:
      - "gateway": directly authenticated gateway-level heartbeat/session
      - "device": authenticated device-level telemetry/status associated with this gateway
    """
    if not gateway_id:
        return
    ts = _to_utc(timestamp) or datetime.now(timezone.utc)
    proto = protocol.upper()
    norm_scope = "gateway" if scope == "gateway" else "device"
    record = json.dumps(
        {
            "gateway_id": str(gateway_id),
            "protocol": proto,
            "device_id": str(device_id) if device_id else None,
            "event_type": event_type,
            "scope": norm_scope,
            "timestamp": ts.isoformat(),
        }
    )
    try:
        r = get_redis_client()
        r.setex(f"localiot:gateway:{gateway_id}:activity:{proto}", GATEWAY_ACTIVITY_TTL_SECONDS, record)
        r.setex(f"localiot:gateway:{gateway_id}:activity:{proto}:{norm_scope}", GATEWAY_ACTIVITY_TTL_SECONDS, record)
    except Exception as exc:
        logger.debug(f"Could not record gateway activity in Redis for {gateway_id}: {exc}")


def record_gateway_auth_failure(
    gateway_id: str | None,
    protocol: str,
    *,
    reason: str = "Authentication rejected",
    device_id: str | None = None,
    timestamp: datetime | None = None,
) -> None:
    """Record an authentication failure event for a gateway/protocol in Redis."""
    if not gateway_id:
        return
    ts = _to_utc(timestamp) or datetime.now(timezone.utc)
    proto = protocol.upper()
    record = json.dumps(
        {
            "gateway_id": str(gateway_id),
            "protocol": proto,
            "device_id": str(device_id) if device_id else None,
            "reason": reason,
            "timestamp": ts.isoformat(),
        }
    )
    try:
        r = get_redis_client()
        r.setex(f"localiot:gateway:{gateway_id}:auth_failed:{proto}", GATEWAY_ACTIVITY_TTL_SECONDS, record)
    except Exception as exc:
        logger.debug(f"Could not record gateway auth failure in Redis for {gateway_id}: {exc}")


def _parse_redis_json(raw: Any) -> dict[str, Any] | None:
    if not raw:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def get_gateway_activity(
    gateway_id: str | None,
    protocol: str,
    *,
    scope: str | None = None,
) -> dict[str, Any] | None:
    """Fetch the most recent gateway activity record from Redis."""
    if not gateway_id:
        return None
    proto = protocol.upper()
    key = (
        f"localiot:gateway:{gateway_id}:activity:{proto}:{scope}"
        if scope
        else f"localiot:gateway:{gateway_id}:activity:{proto}"
    )
    try:
        r = get_redis_client()
        return _parse_redis_json(r.get(key))
    except Exception:
        return None


def get_gateway_auth_failure(gateway_id: str | None, protocol: str) -> dict[str, Any] | None:
    """Fetch the most recent authentication failure record for a gateway/protocol."""
    if not gateway_id:
        return None
    try:
        r = get_redis_client()
        return _parse_redis_json(r.get(f"localiot:gateway:{gateway_id}:auth_failed:{protocol.upper()}"))
    except Exception:
        return None


def register_gateway_ws_session(
    gateway_id: str,
    session_id: str,
    *,
    direction: str = "inbound",
    device_id: str | None = None,
) -> None:
    """Register an active WebSocket session associated with a gateway in Redis."""
    if not gateway_id:
        return
    now = datetime.now(timezone.utc)
    try:
        r = get_redis_client()
        r.hset(
            f"localiot:gateway:{gateway_id}:ws_sessions",
            session_id,
            json.dumps(
                {
                    "session_id": session_id,
                    "direction": direction,
                    "device_id": device_id,
                    "connected_at": now.isoformat(),
                }
            ),
        )
        r.expire(f"localiot:gateway:{gateway_id}:ws_sessions", 86400)
        record_gateway_activity(
            gateway_id,
            "WEBSOCKET",
            device_id=device_id,
            event_type=f"ws_{direction}",
            scope="gateway" if not device_id else "device",
            timestamp=now,
        )
    except Exception as exc:
        logger.debug(f"Failed registering WebSocket session for gateway {gateway_id}: {exc}")


def unregister_gateway_ws_session(gateway_id: str, session_id: str) -> None:
    """Remove a closed WebSocket session for a gateway from Redis."""
    if not gateway_id:
        return
    try:
        r = get_redis_client()
        r.hdel(f"localiot:gateway:{gateway_id}:ws_sessions", session_id)
    except Exception as exc:
        logger.debug(f"Failed unregistering WebSocket session for gateway {gateway_id}: {exc}")


def get_active_ws_sessions(gateway_id: str | None) -> list[dict[str, Any]]:
    """Return active WebSocket session descriptors for a gateway from Redis."""
    if not gateway_id:
        return []
    try:
        r = get_redis_client()
        raw_map = r.hgetall(f"localiot:gateway:{gateway_id}:ws_sessions") or {}
        sessions: list[dict[str, Any]] = []
        for raw_val in raw_map.values():
            parsed = _parse_redis_json(raw_val)
            if parsed:
                sessions.append(parsed)
        return sessions
    except Exception:
        return []


def _check_worker_heartbeat(worker_name: str) -> bool | None:
    try:
        r = get_redis_client()
        return bool(r.exists(f"localiot:worker:{worker_name}:heartbeat"))
    except Exception:
        return None


def _parse_iso_utc(raw_ts: Any) -> datetime | None:
    if not raw_ts:
        return None
    try:
        return _to_utc(datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00")))
    except ValueError:
        return None


def _resolve_communication_evidence(
    db: Session | None,
    gateway: Gateway | None,
    protocol: str,
) -> dict[str, Any]:
    """
    Collect separate gateway-level heartbeat evidence, associated device
    telemetry evidence, DB `gateway.last_seen`, and recent auth failures.
    """
    evidence: dict[str, Any] = {
        "gateway_heartbeat_at": None,
        "device_activity_at": None,
        "gateway_last_seen": _to_utc(gateway.last_seen) if gateway else None,
        "auth_failed_at": None,
        "auth_failed_reason": None,
        "latest_at": None,
        "evidence_scope": "none",
        "meta": {},
    }
    if gateway is None:
        return evidence

    gw_id = str(gateway.id)
    meta: dict[str, Any] = {}

    gw_act = get_gateway_activity(gw_id, protocol, scope="gateway")
    dev_act = get_gateway_activity(gw_id, protocol, scope="device")
    generic_act = get_gateway_activity(gw_id, protocol)

    if gw_act:
        evidence["gateway_heartbeat_at"] = _parse_iso_utc(gw_act.get("timestamp"))
    if dev_act:
        evidence["device_activity_at"] = _parse_iso_utc(dev_act.get("timestamp"))
        if dev_act.get("device_id"):
            meta["last_device_id"] = dev_act.get("device_id")

    if generic_act:
        gen_ts = _parse_iso_utc(generic_act.get("timestamp"))
        gen_scope = generic_act.get("scope", "device")
        if gen_ts is not None:
            if gen_scope == "gateway":
                if evidence["gateway_heartbeat_at"] is None or gen_ts > evidence["gateway_heartbeat_at"]:
                    evidence["gateway_heartbeat_at"] = gen_ts
            else:
                if evidence["device_activity_at"] is None or gen_ts > evidence["device_activity_at"]:
                    evidence["device_activity_at"] = gen_ts
            meta["last_event_type"] = generic_act.get("event_type")
            if generic_act.get("device_id"):
                meta["last_device_id"] = generic_act.get("device_id")

    auth_fail = get_gateway_auth_failure(gw_id, protocol)
    if auth_fail:
        evidence["auth_failed_at"] = _parse_iso_utc(auth_fail.get("timestamp"))
        evidence["auth_failed_reason"] = auth_fail.get("reason")

    if db is not None:
        active_devices_count = (
            db.scalar(
                select(func.count(Device.id)).where(
                    Device.gateway_id == gateway.id,
                    Device.is_active == True,  # noqa: E712
                )
            )
            or 0
        )
        meta["active_devices_count"] = active_devices_count

        max_device_last_seen = _to_utc(
            db.scalar(
                select(func.max(Device.last_seen)).where(
                    Device.gateway_id == gateway.id,
                    Device.is_active == True,  # noqa: E712
                )
            )
        )
        if max_device_last_seen is not None:
            if evidence["device_activity_at"] is None or max_device_last_seen > evidence["device_activity_at"]:
                evidence["device_activity_at"] = max_device_last_seen

        active_credentials_count = (
            db.scalar(
                select(func.count(DeviceCredential.id))
                .join(Device, DeviceCredential.device_id == Device.id)
                .where(
                    Device.gateway_id == gateway.id,
                    Device.is_active == True,  # noqa: E712
                    DeviceCredential.is_active == True,  # noqa: E712
                    DeviceCredential.revoked_at.is_(None),
                )
            )
            or 0
        )
        meta["active_credentials_count"] = active_credentials_count

        if protocol == "HTTP":
            max_cred_used = _to_utc(
                db.scalar(
                    select(func.max(DeviceCredential.last_used_at))
                    .join(Device, DeviceCredential.device_id == Device.id)
                    .where(
                        Device.gateway_id == gateway.id,
                        Device.is_active == True,  # noqa: E712
                        DeviceCredential.is_active == True,  # noqa: E712
                        DeviceCredential.revoked_at.is_(None),
                    )
                )
            )
            if max_cred_used is not None:
                if evidence["device_activity_at"] is None or max_cred_used > evidence["device_activity_at"]:
                    evidence["device_activity_at"] = max_cred_used

    gw_hb = evidence["gateway_heartbeat_at"]
    dev_ts = evidence["device_activity_at"]
    gw_db = evidence["gateway_last_seen"]

    candidates: list[tuple[datetime, str]] = []
    if gw_hb is not None:
        candidates.append((gw_hb, "gateway_heartbeat"))
    if dev_ts is not None:
        candidates.append((dev_ts, "associated_device_telemetry"))
    if gw_db is not None:
        # DB last_seen alone may reflect associated device ingestion if no Redis gateway heartbeat exists
        candidates.append((gw_db, "gateway_record" if gw_hb is not None else "associated_device_telemetry"))

    if candidates:
        latest_at, scope = max(candidates, key=lambda x: x[0])
        evidence["latest_at"] = latest_at
        evidence["evidence_scope"] = scope

    evidence["meta"] = meta
    return evidence


# ---------------------------------------------------------------------------
# Saved-gateway protocol verification strategies
# ---------------------------------------------------------------------------

def _verify_mqtt_saved(
    payload: GatewayVerifyRequest,
    gateway: Gateway,
    db: Session | None,
    verified_at: datetime,
) -> GatewayVerifyResponse:
    """
    Verify saved MQTT gateway connectivity from broker availability and
    authenticated gateway heartbeat or associated device telemetry.
    Never probes MQTT ports on the edge gateway's IP address.
    """
    if not settings.mqtt_host:
        return _build_response(
            gateway=gateway,
            protocol="MQTT",
            connected=False,
            connection_status="NOT_CONFIGURED",
            last_seen=gateway.last_seen,
            message="MQTT broker host is not configured on the server.",
            verified_at=verified_at,
            verification_strategy="mqtt_broker_and_session",
            broker_reachable=False,
        )

    broker_port = settings.mqtt_effective_port
    broker_latency = _probe_tcp_port(settings.mqtt_host, broker_port, timeout=1.0)
    broker_reachable = broker_latency is not None
    worker_online = _check_worker_heartbeat("mqtt-worker")

    ev = _resolve_communication_evidence(db, gateway, "MQTT")
    gw_hb: datetime | None = ev["gateway_heartbeat_at"]
    dev_ts: datetime | None = ev["device_activity_at"]
    latest_at: datetime | None = ev["latest_at"]
    auth_failed_at: datetime | None = ev["auth_failed_at"]

    details: dict[str, Any] = {
        "broker_host": settings.mqtt_host,
        "broker_port": broker_port,
        "broker_tls": settings.mqtt_use_tls,
        "direction": "outbound_from_gateway_to_broker",
        "gateway_session_verified": False,
        "associated_device_activity_verified": False,
        "evidence_scope": ev["evidence_scope"],
        **ev["meta"],
    }
    if worker_online is not None:
        details["mqtt_worker_online"] = worker_online

    if auth_failed_at is not None and (latest_at is None or auth_failed_at > latest_at):
        reason = ev["auth_failed_reason"] or "MQTT credentials rejected by broker/platform."
        return _build_response(
            gateway=gateway,
            protocol="MQTT",
            connected=False,
            connection_status="AUTH_FAILED",
            last_seen=latest_at,
            message=f"MQTT authentication failed: {reason}",
            verified_at=verified_at,
            verification_strategy="mqtt_broker_and_session",
            details={**details, "auth_failed_at": auth_failed_at.isoformat()},
            latency_ms=broker_latency,
            broker_reachable=broker_reachable,
        )

    if not broker_reachable:
        return _build_response(
            gateway=gateway,
            protocol="MQTT",
            connected=False,
            connection_status="OFFLINE",
            last_seen=latest_at,
            message=f"MQTT broker at {settings.mqtt_host}:{broker_port} is unreachable.",
            verified_at=verified_at,
            verification_strategy="mqtt_broker_and_session",
            details=details,
            broker_reachable=False,
        )

    if latest_at is None:
        return _build_response(
            gateway=gateway,
            protocol="MQTT",
            connected=False,
            connection_status="AWAITING_HEARTBEAT",
            last_seen=None,
            message="Gateway registered. Awaiting authenticated MQTT communication.",
            verified_at=verified_at,
            verification_strategy="mqtt_broker_and_session",
            details=details,
            latency_ms=broker_latency,
            broker_reachable=True,
        )

    window = payload.heartbeat_window_seconds
    if gw_hb is not None:
        gw_age = max(0.0, (verified_at - gw_hb).total_seconds())
        if gw_age <= window:
            details["gateway_session_verified"] = True
            details["last_seen_age_seconds"] = round(gw_age, 1)
            return _build_response(
                gateway=gateway,
                protocol="MQTT",
                connected=True,
                connection_status="ONLINE",
                last_seen=gw_hb,
                message=f"Authenticated gateway MQTT heartbeat verified ({_format_age(gw_age)} ago).",
                verified_at=verified_at,
                verification_strategy="mqtt_broker_and_session",
                details=details,
                latency_ms=broker_latency,
                broker_reachable=True,
            )

    effective_dev_ts = dev_ts or latest_at
    age_seconds = max(0.0, (verified_at - effective_dev_ts).total_seconds())
    details["last_seen_age_seconds"] = round(age_seconds, 1)
    if age_seconds <= window:
        details["associated_device_activity_verified"] = True
        details["evidence_scope"] = "associated_device_telemetry"
        return _build_response(
            gateway=gateway,
            protocol="MQTT",
            connected=True,
            connection_status="ONLINE",
            last_seen=effective_dev_ts,
            message=(
                f"Associated device MQTT telemetry received {_format_age(age_seconds)} ago; "
                "dedicated gateway-level MQTT identity is not independently verified."
            ),
            verified_at=verified_at,
            verification_strategy="mqtt_broker_and_session",
            details=details,
            latency_ms=broker_latency,
            broker_reachable=True,
        )

    return _build_response(
        gateway=gateway,
        protocol="MQTT",
        connected=False,
        connection_status="OFFLINE",
        last_seen=latest_at,
        message=(
            f"Gateway MQTT communication timed out (last activity {_format_age(age_seconds)} ago; "
            f"threshold {window}s)."
        ),
        verified_at=verified_at,
        verification_strategy="mqtt_broker_and_session",
        details=details,
        latency_ms=broker_latency,
        broker_reachable=True,
    )


def _verify_http_saved(
    payload: GatewayVerifyRequest,
    gateway: Gateway,
    db: Session | None,
    verified_at: datetime,
) -> GatewayVerifyResponse:
    """Verify saved HTTP gateway connectivity via recent authenticated HTTP requests or heartbeats."""
    ev = _resolve_communication_evidence(db, gateway, "HTTP")
    latest_at: datetime | None = ev["latest_at"]
    auth_failed_at: datetime | None = ev["auth_failed_at"]
    details: dict[str, Any] = {
        "direction": "inbound_authenticated_http",
        "evidence_scope": ev["evidence_scope"],
        "gateway_session_verified": ev["gateway_heartbeat_at"] is not None,
        **ev["meta"],
    }

    if auth_failed_at is not None and (latest_at is None or auth_failed_at > latest_at):
        reason = ev["auth_failed_reason"] or "Invalid X-Device-Key or gateway HTTP credentials."
        return _build_response(
            gateway=gateway,
            protocol="HTTP",
            connected=False,
            connection_status="AUTH_FAILED",
            last_seen=latest_at,
            message=f"HTTP authentication failed: {reason}",
            verified_at=verified_at,
            verification_strategy="http_authenticated_activity",
            details={**details, "auth_failed_at": auth_failed_at.isoformat()},
        )

    if latest_at is None:
        return _build_response(
            gateway=gateway,
            protocol="HTTP",
            connected=False,
            connection_status="AWAITING_HEARTBEAT",
            last_seen=None,
            message="Gateway registered. Awaiting authenticated HTTP request or heartbeat.",
            verified_at=verified_at,
            verification_strategy="http_authenticated_activity",
            details=details,
        )

    age_seconds = max(0.0, (verified_at - latest_at).total_seconds())
    details["last_seen_age_seconds"] = round(age_seconds, 1)
    if age_seconds <= payload.heartbeat_window_seconds:
        return _build_response(
            gateway=gateway,
            protocol="HTTP",
            connected=True,
            connection_status="ONLINE",
            last_seen=latest_at,
            message=f"Authenticated HTTP communication verified (last request {_format_age(age_seconds)} ago).",
            verified_at=verified_at,
            verification_strategy="http_authenticated_activity",
            details=details,
        )

    return _build_response(
        gateway=gateway,
        protocol="HTTP",
        connected=False,
        connection_status="OFFLINE",
        last_seen=latest_at,
        message=(
            f"No recent authenticated HTTP activity (last seen {_format_age(age_seconds)} ago; "
            f"threshold {payload.heartbeat_window_seconds}s)."
        ),
        verified_at=verified_at,
        verification_strategy="http_authenticated_activity",
        details=details,
    )


def _perform_coap_exchange(uri: str, timeout: float | None = None) -> tuple[int, str, float]:
    """Send a Confirmable CoAP GET request over UDP and return (code_int, code_str, latency_ms)."""
    import aiocoap

    req_timeout = timeout or _probe_timeout()

    async def _exchange() -> tuple[int, str, float]:
        ctx = await aiocoap.Context.create_client_context()
        start = time.perf_counter()
        try:
            msg = aiocoap.Message(code=aiocoap.GET, uri=uri)
            resp = await asyncio.wait_for(ctx.request(msg).response, timeout=req_timeout)
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            return int(resp.code), str(resp.code), latency_ms
        finally:
            await ctx.shutdown()

    return _run_coro(_exchange)


def _parse_authorized_url(
    endpoint_url: str,
    allowed_schemes: set[str],
    default_port: int,
) -> tuple[str, str, int]:
    """Parse a protocol URL and validate its scheme and host against authorized lab CIDRs."""
    parsed = urlparse(endpoint_url.strip())
    if parsed.scheme not in allowed_schemes or not parsed.hostname:
        raise ValueError(f"Invalid endpoint_url '{endpoint_url}'. Expected scheme in {sorted(allowed_schemes)}.")
    host = _validate_target_host(parsed.hostname)
    port = parsed.port or default_port
    return endpoint_url.strip(), host, port


def _verify_coap_exchange(
    payload: GatewayVerifyRequest,
    gateway: Gateway | None,
    db: Session | None,
    verified_at: datetime,
) -> GatewayVerifyResponse:
    """
    Verify CoAP connectivity using recent authenticated CoAP session telemetry/heartbeat
    (push-mode edge devices) or an outbound UDP CoAP exchange with a configured endpoint.
    """
    endpoint_url = payload.endpoint_url.strip() if payload.endpoint_url else None
    port = payload.port or PROTOCOL_DEFAULT_PORTS["COAP"]
    target_ip: str | None = None
    discovered_ip: str | None = None
    mac_address: str | None = None
    persisted_last_seen = _to_utc(gateway.last_seen) if gateway else None
    ev = _resolve_communication_evidence(db, gateway, "COAP") if gateway is not None else {
        "latest_at": None,
        "auth_failed_at": None,
        "auth_failed_reason": None,
        "evidence_scope": "none",
        "meta": {},
    }
    latest_at: datetime | None = ev["latest_at"]
    auth_failed_at: datetime | None = ev["auth_failed_at"]

    if gateway is not None and auth_failed_at is not None and (latest_at is None or auth_failed_at > latest_at):
        return _build_response(
            gateway=gateway,
            protocol="COAP",
            connected=False,
            connection_status="AUTH_FAILED",
            last_seen=latest_at,
            message=f"CoAP authentication failed: {ev['auth_failed_reason'] or 'rejected'}",
            verified_at=verified_at,
            verification_strategy="coap_session_and_udp",
            details={"auth_failed_at": auth_failed_at.isoformat(), **ev["meta"]},
        )

    if gateway is not None and latest_at is not None and not endpoint_url and not gateway.ip_address:
        age_seconds = max(0.0, (verified_at - latest_at).total_seconds())
        if age_seconds <= payload.heartbeat_window_seconds:
            return _build_response(
                gateway=gateway,
                protocol="COAP",
                connected=True,
                connection_status="ONLINE",
                last_seen=latest_at,
                message=f"Authenticated CoAP communication verified ({_format_age(age_seconds)} ago).",
                verified_at=verified_at,
                verification_strategy="coap_session_and_udp",
                details={"evidence_scope": ev["evidence_scope"], **ev["meta"]},
                reachable_port=port,
            )

    if endpoint_url:
        if gateway is not None and gateway.ip_address:
            try:
                _, parsed_host, port = _parse_authorized_url(endpoint_url, {"coap", "coaps"}, port)
            except ValueError as exc:
                return _build_response(
                    gateway=gateway,
                    protocol="COAP",
                    connected=False,
                    connection_status="INVALID_INPUT",
                    last_seen=persisted_last_seen,
                    message=str(exc),
                    verified_at=verified_at,
                    verification_strategy="coap_udp_exchange",
                )
            if parsed_host != gateway.ip_address.strip():
                return _build_response(
                    gateway=gateway,
                    protocol="COAP",
                    connected=False,
                    connection_status="INVALID_INPUT",
                    last_seen=persisted_last_seen,
                    message=(
                        f"CoAP endpoint host '{parsed_host}' does not match saved gateway IP '{gateway.ip_address}'."
                    ),
                    verified_at=verified_at,
                    verification_strategy="endpoint_authorization",
                )
            target_ip = parsed_host
        else:
            try:
                endpoint_url, target_ip, port = _parse_authorized_url(endpoint_url, {"coap", "coaps"}, port)
            except ValueError as exc:
                return _build_response(
                    gateway=gateway,
                    protocol="COAP",
                    connected=False,
                    connection_status="INVALID_INPUT",
                    last_seen=persisted_last_seen,
                    message=str(exc),
                    verified_at=verified_at,
                    verification_strategy="coap_udp_exchange",
                )
    else:
        target_ip, discovered_ip, mac_address, err_resp = _resolve_endpoint_host(
            payload, gateway, verified_at, "COAP"
        )
        if err_resp is not None:
            return err_resp
        if target_ip:
            endpoint_url = f"coap://{_format_host_for_url(target_ip)}:{port}/.well-known/core"

    if not endpoint_url:
        return _build_response(
            gateway=gateway,
            protocol="COAP",
            connected=False,
            connection_status="NOT_CONFIGURED",
            last_seen=persisted_last_seen,
            message="CoAP endpoint IP address or coap:// URL is not configured.",
            verified_at=verified_at,
            verification_strategy="coap_udp_exchange",
            mac_address=mac_address,
        )

    try:
        code_num, code_str, latency_ms = _perform_coap_exchange(endpoint_url)
        return _build_response(
            gateway=gateway,
            protocol="COAP",
            connected=True,
            connection_status="ONLINE",
            last_seen=persisted_last_seen,
            message=f"CoAP UDP exchange succeeded with {endpoint_url} (response {code_str}).",
            verified_at=verified_at,
            verification_strategy="coap_udp_exchange",
            details={"endpoint_url": endpoint_url, "transport": "UDP", "coap_code": code_num, "coap_status": code_str},
            target_ip=target_ip,
            discovered_ip=discovered_ip,
            mac_address=mac_address,
            checked_ports=[port],
            reachable_port=port,
            latency_ms=latency_ms,
        )
    except Exception as exc:
        if gateway is not None and latest_at is not None:
            age_seconds = max(0.0, (verified_at - latest_at).total_seconds())
            if age_seconds <= payload.heartbeat_window_seconds:
                return _build_response(
                    gateway=gateway,
                    protocol="COAP",
                    connected=True,
                    connection_status="ONLINE",
                    last_seen=latest_at,
                    message=f"Authenticated inbound CoAP telemetry verified ({_format_age(age_seconds)} ago).",
                    verified_at=verified_at,
                    verification_strategy="coap_session_and_udp",
                    details={"evidence_scope": ev["evidence_scope"], "probe_note": str(exc), **ev["meta"]},
                    target_ip=target_ip,
                    discovered_ip=discovered_ip,
                    mac_address=mac_address,
                    reachable_port=port,
                )
        return _build_response(
            gateway=gateway,
            protocol="COAP",
            connected=False,
            connection_status="OFFLINE",
            last_seen=latest_at or persisted_last_seen,
            message=f"CoAP UDP exchange failed for {endpoint_url}: {exc}",
            verified_at=verified_at,
            verification_strategy="coap_udp_exchange",
            details={"endpoint_url": endpoint_url, "transport": "UDP", "error": str(exc)},
            target_ip=target_ip,
            discovered_ip=discovered_ip,
            mac_address=mac_address,
            checked_ports=[port],
        )


def _perform_websocket_handshake(uri: str, timeout: float | None = None) -> float:
    """Open and cleanly close an outbound WebSocket handshake; returns latency in ms."""
    import websockets

    ws_timeout = timeout or _probe_timeout()

    async def _handshake() -> float:
        start = time.perf_counter()
        async with websockets.connect(uri, open_timeout=ws_timeout, close_timeout=1.0):
            return round((time.perf_counter() - start) * 1000.0, 2)

    return _run_coro(_handshake)


def _is_ws_auth_error(exc: Exception) -> bool:
    resp = getattr(exc, "response", None)
    status_code = getattr(resp, "status_code", None) or getattr(exc, "status_code", None)
    if status_code in (401, 403):
        return True
    msg = str(exc).lower()
    return "401" in msg or "403" in msg or "unauthorized" in msg or "forbidden" in msg


def _verify_websocket_saved(
    payload: GatewayVerifyRequest,
    gateway: Gateway,
    db: Session | None,
    verified_at: datetime,
) -> GatewayVerifyResponse:
    """Verify saved WebSocket gateway connectivity with respect to communication direction."""
    direction = payload.direction
    active_sessions = get_active_ws_sessions(str(gateway.id))
    ev = _resolve_communication_evidence(db, gateway, "WEBSOCKET")
    latest_at: datetime | None = ev["latest_at"]
    auth_failed_at: datetime | None = ev["auth_failed_at"]

    if auth_failed_at is not None and (latest_at is None or auth_failed_at > latest_at) and not active_sessions:
        return _build_response(
            gateway=gateway,
            protocol="WEBSOCKET",
            connected=False,
            connection_status="AUTH_FAILED",
            last_seen=latest_at,
            message=f"WebSocket authentication failed: {ev['auth_failed_reason'] or 'rejected'}",
            verified_at=verified_at,
            verification_strategy="websocket_session_and_direction",
            details={"direction": direction or "inbound"},
        )

    if direction in (None, "inbound", "bidirectional") and active_sessions:
        matching = (
            active_sessions
            if direction is None
            else [s for s in active_sessions if s.get("direction") in (direction, "bidirectional")]
        )
        if matching:
            return _build_response(
                gateway=gateway,
                protocol="WEBSOCKET",
                connected=True,
                connection_status="ONLINE",
                last_seen=latest_at,
                message=f"Active WebSocket session verified ({len(matching)} active session(s)).",
                verified_at=verified_at,
                verification_strategy="websocket_session_and_direction",
                details={
                    "direction": direction or matching[0].get("direction", "inbound"),
                    "active_sessions": len(matching),
                    **ev["meta"],
                },
            )

    if direction in ("outbound", "bidirectional") or (direction is None and (payload.endpoint_url or gateway.ip_address)):
        port = payload.port or PROTOCOL_DEFAULT_PORTS["WEBSOCKET"]
        endpoint_url = payload.endpoint_url.strip() if payload.endpoint_url else None
        target_ip: str | None = None
        discovered_ip: str | None = None
        mac_address: str | None = None

        if endpoint_url:
            try:
                endpoint_url, target_ip, port = _parse_authorized_url(endpoint_url, {"ws", "wss"}, port)
            except ValueError as exc:
                return _build_response(
                    gateway=gateway,
                    protocol="WEBSOCKET",
                    connected=False,
                    connection_status="INVALID_INPUT",
                    last_seen=latest_at,
                    message=str(exc),
                    verified_at=verified_at,
                    verification_strategy="websocket_session_and_direction",
                )
            if gateway.ip_address and target_ip != gateway.ip_address.strip():
                return _build_response(
                    gateway=gateway,
                    protocol="WEBSOCKET",
                    connected=False,
                    connection_status="INVALID_INPUT",
                    last_seen=latest_at,
                    message=f"WebSocket host '{target_ip}' does not match saved gateway IP '{gateway.ip_address}'.",
                    verified_at=verified_at,
                    verification_strategy="endpoint_authorization",
                )
        else:
            target_ip, discovered_ip, mac_address, err_resp = _resolve_endpoint_host(
                payload, gateway, verified_at, "WEBSOCKET"
            )
            if err_resp is not None:
                return err_resp
            if target_ip:
                scheme = "wss" if port == 443 else "ws"
                endpoint_url = f"{scheme}://{_format_host_for_url(target_ip)}:{port}"

        if not endpoint_url and direction == "outbound":
            return _build_response(
                gateway=gateway,
                protocol="WEBSOCKET",
                connected=False,
                connection_status="NOT_CONFIGURED",
                last_seen=latest_at,
                message="Outbound WebSocket verification requires a configured IP address or ws:// endpoint_url.",
                verified_at=verified_at,
                verification_strategy="websocket_session_and_direction",
            )

        if endpoint_url:
            try:
                latency_ms = _perform_websocket_handshake(endpoint_url)
                return _build_response(
                    gateway=gateway,
                    protocol="WEBSOCKET",
                    connected=True,
                    connection_status="ONLINE",
                    last_seen=latest_at,
                    message=f"WebSocket handshake succeeded with {endpoint_url}.",
                    verified_at=verified_at,
                    verification_strategy="websocket_session_and_direction",
                    details={"direction": "outbound", "endpoint_url": endpoint_url},
                    target_ip=target_ip,
                    discovered_ip=discovered_ip,
                    mac_address=mac_address,
                    checked_ports=[port],
                    reachable_port=port,
                    latency_ms=latency_ms,
                )
            except Exception as exc:
                status_name = "AUTH_FAILED" if _is_ws_auth_error(exc) else "OFFLINE"
                return _build_response(
                    gateway=gateway,
                    protocol="WEBSOCKET",
                    connected=False,
                    connection_status=status_name,
                    last_seen=latest_at,
                    message=f"WebSocket handshake failed for {endpoint_url}: {exc}",
                    verified_at=verified_at,
                    verification_strategy="websocket_session_and_direction",
                    details={"direction": direction or "outbound", "endpoint_url": endpoint_url, "error": str(exc)},
                    target_ip=target_ip,
                    discovered_ip=discovered_ip,
                    mac_address=mac_address,
                    checked_ports=[port],
                )

    if latest_at is not None:
        age_seconds = max(0.0, (verified_at - latest_at).total_seconds())
        if age_seconds <= payload.heartbeat_window_seconds:
            return _build_response(
                gateway=gateway,
                protocol="WEBSOCKET",
                connected=True,
                connection_status="ONLINE",
                last_seen=latest_at,
                message=f"Recent WebSocket activity verified ({_format_age(age_seconds)} ago).",
                verified_at=verified_at,
                verification_strategy="websocket_session_and_direction",
                details={"direction": direction or "inbound", **ev["meta"]},
            )
        return _build_response(
            gateway=gateway,
            protocol="WEBSOCKET",
            connected=False,
            connection_status="OFFLINE",
            last_seen=latest_at,
            message=f"No active WebSocket session (last activity {_format_age(age_seconds)} ago).",
            verified_at=verified_at,
            verification_strategy="websocket_session_and_direction",
            details={"direction": direction or "inbound", **ev["meta"]},
        )

    return _build_response(
        gateway=gateway,
        protocol="WEBSOCKET",
        connected=False,
        connection_status="AWAITING_HEARTBEAT",
        last_seen=None,
        message="Gateway registered. Awaiting active WebSocket session.",
        verified_at=verified_at,
        verification_strategy="websocket_session_and_direction",
        details={"direction": direction or "inbound", **ev["meta"]},
    )


def _recv_exact(sock: socket.socket, length: int) -> bytes:
    chunks: list[bytes] = []
    remaining = length
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise EOFError("Unexpected EOF from endpoint.")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _read_modbus_tcp_registers(
    host: str,
    port: int,
    *,
    unit_id: int,
    function_code: int,
    register_address: int,
    register_count: int,
    timeout: float | None = None,
) -> tuple[list[int], float]:
    """Connect to Modbus TCP, read holding/input registers, and return (registers, latency_ms)."""
    probe_to = timeout or _probe_timeout()
    tx_id = 1
    adu = struct.pack(">HHHBBHH", tx_id, 0, 6, unit_id, function_code, register_address, register_count)

    start = time.perf_counter()
    with socket.create_connection((host, port), timeout=probe_to) as sock:
        sock.settimeout(probe_to)
        sock.sendall(adu)

        mbap = _recv_exact(sock, 7)
        rx_tx_id, rx_proto_id, rx_length, _rx_unit_id = struct.unpack(">HHHB", mbap)
        if rx_tx_id != tx_id or rx_proto_id != 0 or rx_length < 3:
            raise ValueError("Invalid Modbus TCP MBAP response header.")

        pdu = _recv_exact(sock, rx_length - 1)
        rx_fc = pdu[0]
        if rx_fc == (function_code | 0x80):
            exc_code = pdu[1] if len(pdu) > 1 else 0
            exc_name = MODBUS_EXCEPTIONS.get(exc_code, f"Exception 0x{exc_code:02X}")
            raise PermissionError(f"Modbus exception response: {exc_name} (code 0x{exc_code:02X}).")

        if rx_fc != function_code or len(pdu) < 2:
            raise ValueError(f"Unexpected Modbus function code 0x{rx_fc:02X}.")

        byte_count = pdu[1]
        expected_bytes = register_count * 2
        if byte_count != expected_bytes or len(pdu) < 2 + byte_count:
            raise ValueError(f"Unexpected Modbus byte count {byte_count} (expected {expected_bytes}).")

        registers = list(struct.unpack(f">{register_count}H", pdu[2 : 2 + byte_count]))
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return registers, latency_ms


def _verify_modbus_tcp(
    payload: GatewayVerifyRequest,
    gateway: Gateway | None,
    verified_at: datetime,
    *,
    protocol_label: str = "MODBUS_TCP",
) -> GatewayVerifyResponse:
    """Verify Modbus TCP by connecting to the authorized endpoint and reading configured registers."""
    persisted_last_seen = _to_utc(gateway.last_seen) if gateway else None
    target_ip, discovered_ip, mac_address, err_resp = _resolve_endpoint_host(
        payload, gateway, verified_at, protocol_label
    )
    if err_resp is not None:
        return err_resp

    port = payload.port or PROTOCOL_DEFAULT_PORTS["MODBUS_TCP"]
    if not target_ip:
        return _build_response(
            gateway=gateway,
            protocol=protocol_label,
            connected=False,
            connection_status="NOT_CONFIGURED",
            last_seen=persisted_last_seen,
            message="Modbus TCP endpoint IP address (or discoverable MAC address) is not configured.",
            verified_at=verified_at,
            verification_strategy="modbus_tcp_register_read",
            mac_address=mac_address,
        )

    function_code = 0x03
    try:
        try:
            registers, latency_ms = _read_modbus_tcp_registers(
                target_ip,
                port,
                unit_id=payload.unit_id,
                function_code=function_code,
                register_address=payload.register_address,
                register_count=payload.register_count,
            )
        except PermissionError:
            if payload.register_address == 0:
                function_code = 0x04
                registers, latency_ms = _read_modbus_tcp_registers(
                    target_ip,
                    port,
                    unit_id=payload.unit_id,
                    function_code=function_code,
                    register_address=payload.register_address,
                    register_count=payload.register_count,
                )
            else:
                raise

        return _build_response(
            gateway=gateway,
            protocol=protocol_label,
            connected=True,
            connection_status="ONLINE",
            last_seen=persisted_last_seen,
            message=(
                f"Modbus TCP connected to {target_ip}:{port} (unit {payload.unit_id}) and read "
                f"{len(registers)} register(s) from address {payload.register_address}: {registers}."
            ),
            verified_at=verified_at,
            verification_strategy="modbus_tcp_register_read",
            details={
                "unit_id": payload.unit_id,
                "function_code": function_code,
                "register_address": payload.register_address,
                "register_count": payload.register_count,
                "registers": registers,
            },
            target_ip=target_ip,
            discovered_ip=discovered_ip,
            mac_address=mac_address,
            checked_ports=[port],
            reachable_port=port,
            latency_ms=latency_ms,
        )
    except (OSError, EOFError, PermissionError, ValueError) as exc:
        return _build_response(
            gateway=gateway,
            protocol=protocol_label,
            connected=False,
            connection_status="OFFLINE",
            last_seen=persisted_last_seen,
            message=f"Modbus TCP register read failed at {target_ip}:{port}: {exc}",
            verified_at=verified_at,
            verification_strategy="modbus_tcp_register_read",
            details={
                "unit_id": payload.unit_id,
                "register_address": payload.register_address,
                "register_count": payload.register_count,
                "error": str(exc),
            },
            target_ip=target_ip,
            discovered_ip=discovered_ip,
            mac_address=mac_address,
            checked_ports=[port],
        )


def _modbus_crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if (crc & 0x0001) else (crc >> 1)
    return crc


def _verify_modbus_rtu(
    payload: GatewayVerifyRequest,
    gateway: Gateway | None,
    verified_at: datetime,
    *,
    protocol_label: str = "MODBUS_RTU",
) -> GatewayVerifyResponse:
    """Verify Modbus RTU by reading a register through the configured serial connection."""
    persisted_last_seen = _to_utc(gateway.last_seen) if gateway else None
    serial_port = payload.serial_port.strip() if payload.serial_port else None

    if not serial_port:
        return _build_response(
            gateway=gateway,
            protocol=protocol_label,
            connected=False,
            connection_status="NOT_CONFIGURED",
            last_seen=persisted_last_seen,
            message="Modbus RTU serial_port (e.g. /dev/ttyUSB0 or COM3) is not configured.",
            verified_at=verified_at,
            verification_strategy="modbus_rtu_serial_read",
            details={"unit_id": payload.unit_id, "register_address": payload.register_address},
        )

    try:
        serial_mod = importlib.import_module("serial")
    except ImportError:
        return _build_response(
            gateway=gateway,
            protocol=protocol_label,
            connected=False,
            connection_status="NOT_SUPPORTED",
            last_seen=persisted_last_seen,
            message="Modbus RTU serial verification is not supported because 'pyserial' is not installed on the backend.",
            verified_at=verified_at,
            verification_strategy="modbus_rtu_serial_read",
            details={"serial_port": serial_port, "missing_dependency": "pyserial"},
        )

    if os.name != "nt" and not os.path.exists(serial_port):
        return _build_response(
            gateway=gateway,
            protocol=protocol_label,
            connected=False,
            connection_status="OFFLINE",
            last_seen=persisted_last_seen,
            message=f"Serial device '{serial_port}' was not found on the backend host/container.",
            verified_at=verified_at,
            verification_strategy="modbus_rtu_serial_read",
            details={"serial_port": serial_port, "baudrate": payload.baudrate},
        )

    body = struct.pack(">BBHH", payload.unit_id, 0x03, payload.register_address, payload.register_count)
    frame = body + struct.pack("<H", _modbus_crc16(body))
    expected_len = 5 + (payload.register_count * 2)

    start = time.perf_counter()
    try:
        with serial_mod.Serial(port=serial_port, baudrate=payload.baudrate, timeout=_probe_timeout()) as ser:
            ser.write(frame)
            resp = ser.read(expected_len)
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

        if len(resp) < 5:
            raise ValueError("Incomplete or timed-out Modbus RTU serial response.")

        rx_crc = struct.unpack("<H", resp[-2:])[0]
        if _modbus_crc16(resp[:-2]) != rx_crc:
            raise ValueError("Modbus RTU CRC check failed.")

        if resp[1] == 0x83:
            exc_code = resp[2]
            exc_name = MODBUS_EXCEPTIONS.get(exc_code, f"Exception 0x{exc_code:02X}")
            raise PermissionError(f"Modbus RTU exception: {exc_name} (code 0x{exc_code:02X}).")

        if resp[0] != payload.unit_id or resp[1] != 0x03 or len(resp) < expected_len:
            raise ValueError("Unexpected Modbus RTU response frame.")

        registers = list(struct.unpack(f">{payload.register_count}H", resp[3 : 3 + payload.register_count * 2]))
        return _build_response(
            gateway=gateway,
            protocol=protocol_label,
            connected=True,
            connection_status="ONLINE",
            last_seen=persisted_last_seen,
            message=(
                f"Modbus RTU serial read succeeded on {serial_port} (unit {payload.unit_id}, "
                f"address {payload.register_address}): {registers}."
            ),
            verified_at=verified_at,
            verification_strategy="modbus_rtu_serial_read",
            details={
                "serial_port": serial_port,
                "baudrate": payload.baudrate,
                "unit_id": payload.unit_id,
                "register_address": payload.register_address,
                "registers": registers,
            },
            latency_ms=latency_ms,
        )
    except Exception as exc:
        return _build_response(
            gateway=gateway,
            protocol=protocol_label,
            connected=False,
            connection_status="OFFLINE",
            last_seen=persisted_last_seen,
            message=f"Modbus RTU serial read failed on '{serial_port}': {exc}",
            verified_at=verified_at,
            verification_strategy="modbus_rtu_serial_read",
            details={"serial_port": serial_port, "baudrate": payload.baudrate, "error": str(exc)},
        )


def _verify_modbus(
    payload: GatewayVerifyRequest,
    gateway: Gateway | None,
    verified_at: datetime,
) -> GatewayVerifyResponse:
    proto = (payload.protocol or "MODBUS").upper()
    if proto == "MODBUS_RTU" or payload.modbus_mode == "RTU" or (payload.serial_port and payload.modbus_mode != "TCP"):
        return _verify_modbus_rtu(payload, gateway, verified_at, protocol_label=proto)
    return _verify_modbus_tcp(payload, gateway, verified_at, protocol_label=proto)


def _verify_opc_ua(
    payload: GatewayVerifyRequest,
    gateway: Gateway | None,
    verified_at: datetime,
) -> GatewayVerifyResponse:
    """Verify OPC UA by establishing a session and reading a configured node."""
    persisted_last_seen = _to_utc(gateway.last_seen) if gateway else None
    endpoint_url = payload.endpoint_url.strip() if payload.endpoint_url else None
    port = payload.port or PROTOCOL_DEFAULT_PORTS["OPC_UA"]
    node_id = (payload.node_id or "i=2258").strip()
    target_ip: str | None = None
    discovered_ip: str | None = None
    mac_address: str | None = None

    if endpoint_url:
        try:
            endpoint_url, target_ip, port = _parse_authorized_url(endpoint_url, {"opc.tcp"}, port)
        except ValueError as exc:
            return _build_response(
                gateway=gateway,
                protocol="OPC_UA",
                connected=False,
                connection_status="INVALID_INPUT",
                last_seen=persisted_last_seen,
                message=str(exc),
                verified_at=verified_at,
                verification_strategy="opc_ua_session_node_read",
            )
        if gateway is not None and gateway.ip_address and target_ip != gateway.ip_address.strip():
            return _build_response(
                gateway=gateway,
                protocol="OPC_UA",
                connected=False,
                connection_status="INVALID_INPUT",
                last_seen=persisted_last_seen,
                message=f"OPC UA host '{target_ip}' does not match saved gateway IP '{gateway.ip_address}'.",
                verified_at=verified_at,
                verification_strategy="endpoint_authorization",
            )
    else:
        target_ip, discovered_ip, mac_address, err_resp = _resolve_endpoint_host(
            payload, gateway, verified_at, "OPC_UA"
        )
        if err_resp is not None:
            return err_resp
        if target_ip:
            endpoint_url = f"opc.tcp://{_format_host_for_url(target_ip)}:{port}"

    if not endpoint_url or not target_ip:
        return _build_response(
            gateway=gateway,
            protocol="OPC_UA",
            connected=False,
            connection_status="NOT_CONFIGURED",
            last_seen=persisted_last_seen,
            message="OPC UA endpoint IP or opc.tcp:// URL is not configured.",
            verified_at=verified_at,
            verification_strategy="opc_ua_session_node_read",
            mac_address=mac_address,
        )

    try:
        asyncua_mod = importlib.import_module("asyncua")
    except ImportError:
        return _build_response(
            gateway=gateway,
            protocol="OPC_UA",
            connected=False,
            connection_status="NOT_SUPPORTED",
            last_seen=persisted_last_seen,
            message="OPC UA session verification is not supported because 'asyncua' is not installed on the backend.",
            verified_at=verified_at,
            verification_strategy="opc_ua_session_node_read",
            details={"endpoint_url": endpoint_url, "node_id": node_id, "missing_dependency": "asyncua"},
            target_ip=target_ip,
            discovered_ip=discovered_ip,
            mac_address=mac_address,
            checked_ports=[port],
        )

    async def _session_read() -> tuple[str, float]:
        start = time.perf_counter()
        client = asyncua_mod.Client(url=endpoint_url, timeout=_probe_timeout())
        async with client:
            val = await client.get_node(node_id).read_value()
            return str(val), round((time.perf_counter() - start) * 1000.0, 2)

    try:
        node_value, latency_ms = _run_coro(_session_read)
        return _build_response(
            gateway=gateway,
            protocol="OPC_UA",
            connected=True,
            connection_status="ONLINE",
            last_seen=persisted_last_seen,
            message=f"OPC UA session established at {endpoint_url} and read node '{node_id}'.",
            verified_at=verified_at,
            verification_strategy="opc_ua_session_node_read",
            details={"endpoint_url": endpoint_url, "node_id": node_id, "value": node_value},
            target_ip=target_ip,
            discovered_ip=discovered_ip,
            mac_address=mac_address,
            checked_ports=[port],
            reachable_port=port,
            latency_ms=latency_ms,
        )
    except Exception as exc:
        err_lower = str(exc).lower()
        is_auth_err = any(tok in err_lower for tok in ("baduseraccessdenied", "badidentitytoken", "unauthorized", "security"))
        return _build_response(
            gateway=gateway,
            protocol="OPC_UA",
            connected=False,
            connection_status="AUTH_FAILED" if is_auth_err else "OFFLINE",
            last_seen=persisted_last_seen,
            message=f"OPC UA session/node read failed at {endpoint_url} ({node_id}): {exc}",
            verified_at=verified_at,
            verification_strategy="opc_ua_session_node_read",
            details={"endpoint_url": endpoint_url, "node_id": node_id, "error": str(exc)},
            target_ip=target_ip,
            discovered_ip=discovered_ip,
            mac_address=mac_address,
            checked_ports=[port],
        )


# ---------------------------------------------------------------------------
# Public Entrypoints: Pre-save config validation vs Saved live verification
# ---------------------------------------------------------------------------

def verify_pre_save_gateway_config(
    payload: GatewayVerifyRequest,
    *,
    db: Session | None = None,
) -> GatewayVerifyResponse:
    """
    Validate pre-save gateway connection settings without mutating DB state
    and without falsely reporting inbound protocols (MQTT/HTTP/inbound WS) as ONLINE.
    """
    verified_at = datetime.now(timezone.utc)
    protocol = (payload.protocol or "MQTT").upper()

    if payload.mac_address and not normalize_mac(payload.mac_address):
        return _build_response(
            protocol=protocol,
            connected=False,
            connection_status="INVALID_INPUT",
            message="Invalid MAC address format. Expected format like 00:1B:44:11:3A:B7.",
            verified_at=verified_at,
            mac_address=payload.mac_address,
            verification_strategy="pre_save_config_validation",
        )

    if payload.ip_address:
        try:
            _validate_target_host(payload.ip_address)
        except ValueError as exc:
            return _build_response(
                protocol=protocol,
                connected=False,
                connection_status="INVALID_INPUT",
                message=str(exc),
                verified_at=verified_at,
                verification_strategy="pre_save_config_validation",
            )

    if protocol == "MQTT":
        if not settings.mqtt_host:
            return _build_response(
                protocol="MQTT",
                connected=False,
                connection_status="NOT_CONFIGURED",
                message="MQTT broker host is not configured on the platform.",
                verified_at=verified_at,
                verification_strategy="pre_save_mqtt_readiness",
                broker_reachable=False,
            )
        broker_port = settings.mqtt_effective_port
        broker_latency = _probe_tcp_port(settings.mqtt_host, broker_port, timeout=1.0)
        broker_reachable = broker_latency is not None
        if not broker_reachable:
            return _build_response(
                protocol="MQTT",
                connected=False,
                connection_status="OFFLINE",
                message=f"MQTT broker at {settings.mqtt_host}:{broker_port} is unreachable.",
                verified_at=verified_at,
                verification_strategy="pre_save_mqtt_readiness",
                broker_reachable=False,
            )
        return _build_response(
            protocol="MQTT",
            connected=False,
            connection_status="AWAITING_HEARTBEAT",
            message=(
                f"Configuration valid and MQTT broker at {settings.mqtt_host}:{broker_port} is online. "
                "Save the gateway and establish an authenticated MQTT session to verify live connectivity."
            ),
            verified_at=verified_at,
            verification_strategy="pre_save_mqtt_readiness",
            latency_ms=broker_latency,
            broker_reachable=True,
        )

    if protocol == "HTTP":
        return _build_response(
            protocol="HTTP",
            connected=False,
            connection_status="AWAITING_HEARTBEAT",
            message="HTTP gateway configuration is valid. Save the gateway and send an authenticated HTTP request or heartbeat.",
            verified_at=verified_at,
            verification_strategy="pre_save_http_validation",
        )

    if protocol == "COAP":
        return _verify_coap_exchange(payload, None, db, verified_at)

    if protocol == "WEBSOCKET":
        if payload.direction == "outbound" or payload.endpoint_url or payload.ip_address:
            port = payload.port or PROTOCOL_DEFAULT_PORTS["WEBSOCKET"]
            try:
                if payload.endpoint_url:
                    uri, target_ip, port = _parse_authorized_url(payload.endpoint_url, {"ws", "wss"}, port)
                else:
                    target_ip, _, _, err = _resolve_endpoint_host(payload, None, verified_at, "WEBSOCKET")
                    if err is not None:
                        return err
                    if not target_ip:
                        return _build_response(
                            protocol="WEBSOCKET",
                            connected=False,
                            connection_status="NOT_CONFIGURED",
                            message="WebSocket endpoint IP or ws:// URL is required for outbound pre-save test.",
                            verified_at=verified_at,
                            verification_strategy="pre_save_websocket_validation",
                        )
                    scheme = "wss" if port == 443 else "ws"
                    uri = f"{scheme}://{_format_host_for_url(target_ip)}:{port}"
                latency_ms = _perform_websocket_handshake(uri)
                return _build_response(
                    protocol="WEBSOCKET",
                    connected=True,
                    connection_status="ONLINE",
                    message=f"Outbound WebSocket handshake succeeded with {uri}.",
                    verified_at=verified_at,
                    verification_strategy="pre_save_websocket_handshake",
                    target_ip=target_ip,
                    checked_ports=[port],
                    reachable_port=port,
                    latency_ms=latency_ms,
                )
            except Exception as exc:
                return _build_response(
                    protocol="WEBSOCKET",
                    connected=False,
                    connection_status="AUTH_FAILED" if _is_ws_auth_error(exc) else "OFFLINE",
                    message=f"WebSocket handshake failed: {exc}",
                    verified_at=verified_at,
                    verification_strategy="pre_save_websocket_handshake",
                )
        return _build_response(
            protocol="WEBSOCKET",
            connected=False,
            connection_status="AWAITING_HEARTBEAT",
            message="WebSocket configuration is valid. Save the gateway and open an authenticated WebSocket session.",
            verified_at=verified_at,
            verification_strategy="pre_save_websocket_validation",
        )

    if protocol in {"MODBUS", "MODBUS_TCP", "MODBUS_RTU"}:
        return _verify_modbus(payload, None, verified_at)

    if protocol == "OPC_UA":
        return _verify_opc_ua(payload, None, verified_at)

    return _build_response(
        protocol=protocol,
        connected=False,
        connection_status="NOT_SUPPORTED",
        message=f"Protocol '{protocol}' verification is not supported.",
        verified_at=verified_at,
        verification_strategy="pre_save_config_validation",
    )


def verify_saved_gateway(
    db: Session,
    gateway: Gateway,
    payload: GatewayVerifyRequest | None = None,
) -> GatewayVerifyResponse:
    """
    Verify live connectivity for an existing saved Gateway model using the
    protocol-specific verification strategy. Does not mutate `gateway.last_seen`.
    """
    verified_at = datetime.now(timezone.utc)
    protocol = (payload.protocol if payload and payload.protocol else gateway.protocol or "MQTT").upper()

    if not _is_gateway_administratively_active(gateway):
        return _build_response(
            gateway=gateway,
            protocol=protocol,
            connected=False,
            connection_status="DISABLED",
            last_seen=gateway.last_seen,
            message=f"Gateway is administratively disabled (status: {gateway.status}).",
            verified_at=verified_at,
            verification_strategy="administrative_status_check",
            details={"is_active": gateway.is_active},
        )

    req = GatewayVerifyRequest(
        ip_address=(payload.ip_address if payload else None),
        mac_address=(payload.mac_address if payload else None),
        protocol=protocol,
        port=(payload.port if payload else None),
        mqtt_topic=(payload.mqtt_topic if payload and payload.mqtt_topic is not None else gateway.mqtt_topic),
        endpoint_url=(payload.endpoint_url if payload else None),
        modbus_mode=(payload.modbus_mode if payload else None),
        unit_id=(payload.unit_id if payload else 1),
        register_address=(payload.register_address if payload else 0),
        register_count=(payload.register_count if payload else 1),
        serial_port=(payload.serial_port if payload else None),
        baudrate=(payload.baudrate if payload else 9600),
        node_id=(payload.node_id if payload else None),
        direction=(payload.direction if payload else None),
        heartbeat_window_seconds=(
            payload.heartbeat_window_seconds
            if payload
            else settings.gateway_heartbeat_window_seconds
        ),
    )

    if protocol == "MQTT":
        return _verify_mqtt_saved(req, gateway, db, verified_at)
    if protocol == "HTTP":
        return _verify_http_saved(req, gateway, db, verified_at)
    if protocol == "COAP":
        return _verify_coap_exchange(req, gateway, db, verified_at)
    if protocol == "WEBSOCKET":
        return _verify_websocket_saved(req, gateway, db, verified_at)
    if protocol in {"MODBUS", "MODBUS_TCP", "MODBUS_RTU"}:
        return _verify_modbus(req, gateway, verified_at)
    if protocol == "OPC_UA":
        return _verify_opc_ua(req, gateway, verified_at)

    return _build_response(
        gateway=gateway,
        protocol=protocol,
        connected=False,
        connection_status="NOT_SUPPORTED",
        last_seen=gateway.last_seen,
        message=f"Protocol '{protocol}' verification is not supported.",
        verified_at=verified_at,
        verification_strategy="protocol_dispatch",
    )


def verify_gateway_connection(
    payload: GatewayVerifyRequest,
    *,
    db: Session | None = None,
    gateway: Gateway | None = None,
) -> GatewayVerifyResponse:
    """Dispatch to saved-gateway live verification or pre-save config validation."""
    if gateway is not None:
        if db is None:
            raise ValueError("Database session is required when verifying a saved gateway.")
        return verify_saved_gateway(db, gateway, payload)
    return verify_pre_save_gateway_config(payload, db=db)
