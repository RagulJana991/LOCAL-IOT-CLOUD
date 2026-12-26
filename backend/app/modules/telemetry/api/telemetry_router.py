"""
app/modules/telemetry/api/telemetry_router.py

FastAPI router for Telemetry endpoints.
Provides historical querying from InfluxDB, direct HTTP ingestion,
and real-time live-streaming via WebSockets.

Mounted at: /
"""

import asyncio
from datetime import datetime, timezone
import json
import logging
import re
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope, get_access_scope
from app.core.auth import get_current_user
from app.core.constants import AggregationFunction
from app.core.tenant_guard import TenantGuard
from app.database.influx import query_api, settings
from app.database.redis import get_redis_client
from app.database.session import SessionLocal, get_db
from app.modules.devices.models.device import Device
from app.modules.devices.security.device_authenticator import DeviceAuthenticator
from app.modules.devices.security.device_credentials import parse_device_key
from app.modules.gateways.models.gateway import Gateway
from app.modules.gateways.services.connection_verifier import (
    record_gateway_activity,
    register_gateway_ws_session,
    unregister_gateway_ws_session,
)
from app.modules.sensors.models.sensor import Sensor
from app.modules.telemetry.dependencies import get_authenticated_device
from app.modules.telemetry.schemas.telemetry import (
    DeviceHeartbeatRequest,
    DeviceHeartbeatResponse,
    DeviceSouthboundStatusRequest,
    DeviceSouthboundStatusResponse,
    TelemetryHistoryResponse,
    TelemetryLatestResponse,
    TelemetryPointResponse,
    TelemetryIngestRequest,
    TelemetryIngestResponse,
)
from app.modules.telemetry.schemas.websocket import (
    TelemetryWebSocketTicketRequest,
    TelemetryWebSocketTicketResponse,
)
from app.modules.telemetry.services.coap_session_service import (
    CoapSessionService,
    is_dtls_supported,
)
from app.modules.telemetry.services.telemetry_ingest_service import TelemetryIngestService
from app.modules.telemetry.services.websocket_ticket_service import (
    DeviceWebSocketTicketService,
    TICKET_TTL_SECONDS,
    WebSocketTicketService,
)
from app.modules.users.models.user import User

logger = logging.getLogger(__name__)

router = APIRouter(
    tags=["Telemetry"],
)


# ---------------------------------------------------------------------------
# Helper Query Functions
# ---------------------------------------------------------------------------

_FLUX_REL_TIME_RE = re.compile(r"^-\d+[smhdw]$")
_FLUX_ISO_TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?$")


def _sanitize_flux_time_bound(raw: str, *, is_start: bool = True) -> str:
    """Validate and normalize Flux range time bounds, supporting 'all' for full history."""
    val = (raw or "").strip()
    if is_start and val.lower() in {"all", "0"}:
        return "1970-01-01T00:00:00Z"
    if val == "now()" or _FLUX_REL_TIME_RE.match(val) or _FLUX_ISO_TIME_RE.match(val):
        return val
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Invalid time range bound: '{raw}'.",
    )


def _load_device_sensor_metadata(db: Optional[Session], device_id: str) -> dict[str, dict[str, Optional[str]]]:
    meta: dict[str, dict[str, Optional[str]]] = {}
    if not db:
        return meta
    try:
        sensors = db.query(Sensor).filter(Sensor.device_id == device_id).all()
        for s in sensors:
            meta[s.code] = {
                "sensor_name": s.name,
                "sensor_type": s.sensor_type,
                "unit": s.unit,
                "data_type": s.data_type,
            }
    except Exception as db_err:
        logger.warning(f"Failed fetching sensor metadata from MySQL: {db_err}")
    return meta


def _parse_ts_utc(ts_val: object) -> datetime:
    if isinstance(ts_val, datetime):
        return ts_val.replace(tzinfo=timezone.utc) if ts_val.tzinfo is None else ts_val.astimezone(timezone.utc)
    if isinstance(ts_val, str):
        try:
            dt = datetime.fromisoformat(ts_val.replace("Z", "+00:00"))
            return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
        except ValueError:
            pass
    return datetime.min.replace(tzinfo=timezone.utc)


def _query_latest_telemetry_by_device_id(
    device_id: str,
    db: Optional[Session] = None,
) -> list[TelemetryLatestResponse]:
    """Fetch latest readings from InfluxDB with Redis fallback and MySQL metadata enrichment."""
    sensor_meta = _load_device_sensor_metadata(db, device_id)
    query = f'''
    from(bucket: "{settings.influx_bucket}")
      |> range(start: -30d)
      |> filter(fn: (r) => r["_measurement"] == "telemetry")
      |> filter(fn: (r) => r["device_id"] == "{device_id}")
      |> last()
    '''

    tables = []
    try:
        tables = query_api.query(query, org=settings.influx_org)
    except Exception as e:
        logger.error(f"InfluxDB query failure: {e}")

    latest_readings = {}
    for table in tables:
        for record in table.records:
            sensor_code = record.values.get("sensor_code")
            sensor_type = record.values.get("sensor_type")
            field = record.get_field()
            val = record.get_value()
            ts = record.get_time()

            if sensor_code not in latest_readings:
                latest_readings[sensor_code] = {
                    "sensor_code": sensor_code,
                    "sensor_type": sensor_type,
                    "timestamp": ts,
                }

            if field == "value":
                latest_readings[sensor_code]["value"] = val
            elif field == "raw_value":
                latest_readings[sensor_code]["raw_value"] = val

    if not latest_readings:
        try:
            r = get_redis_client()
            keys = r.keys(f"telemetry:latest:{device_id}:*")
            for k in keys:
                raw_str = r.get(k)
                if raw_str:
                    item_data = json.loads(raw_str)
                    s_code = item_data.get("sensor_code", "UNKNOWN")
                    latest_readings[s_code] = {
                        "sensor_code": s_code,
                        "sensor_type": item_data.get("sensor_type", "sensor"),
                        "sensor_name": item_data.get("sensor_name"),
                        "unit": item_data.get("unit"),
                        "data_type": item_data.get("data_type"),
                        "value": item_data.get("value"),
                        "raw_value": item_data.get("raw_value"),
                        "timestamp": item_data.get("timestamp"),
                        "event_id": item_data.get("event_id"),
                    }
        except Exception as r_err:
            logger.warning(f"Redis latest fallback query failed: {r_err}")

    results = []
    for code, read in latest_readings.items():
        meta = sensor_meta.get(code, {})
        val = read.get("value", read.get("raw_value"))
        inferred_dtype = "number" if isinstance(val, (int, float)) and not isinstance(val, bool) else "string"
        results.append(
            TelemetryLatestResponse(
                sensor_code=code,
                sensor_name=read.get("sensor_name") or meta.get("sensor_name"),
                sensor_type=read.get("sensor_type") or meta.get("sensor_type") or "sensor",
                unit=read.get("unit") if read.get("unit") is not None else meta.get("unit"),
                data_type=read.get("data_type") or meta.get("data_type") or inferred_dtype,
                value=val,
                raw_value=read.get("raw_value", val),
                timestamp=read["timestamp"],
                event_id=read.get("event_id"),
            )
        )
    return results


def _query_history_telemetry(
    device_id: str,
    sensor_codes: Optional[list[str]] = None,
    start_time: str = "-24h",
    end_time: str = "now()",
    aggregation: Optional[AggregationFunction] = None,
    window: Optional[str] = None,
    db: Optional[Session] = None,
) -> TelemetryHistoryResponse:
    """Historical time-series query builder for InfluxDB with Redis fallback."""
    start_clause = _sanitize_flux_time_bound(start_time, is_start=True)
    stop_clause = _sanitize_flux_time_bound(end_time, is_start=False)

    sensor_meta = _load_device_sensor_metadata(db, device_id)

    flux_parts = [
        f'from(bucket: "{settings.influx_bucket}")',
        f'  |> range(start: {start_clause}, stop: {stop_clause})',
        '  |> filter(fn: (r) => r["_measurement"] == "telemetry")',
        f'  |> filter(fn: (r) => r["device_id"] == "{device_id}")'
    ]

    if sensor_codes:
        code_filters = " or ".join([f'r["sensor_code"] == "{code}"' for code in sensor_codes])
        flux_parts.append(f'  |> filter(fn: (r) => {code_filters})')

    if aggregation and window:
        flux_parts.append(f'  |> aggregateWindow(every: {window}, fn: {aggregation.value}, createEmpty: false)')

    query = "\n".join(flux_parts)

    tables = []
    try:
        tables = query_api.query(query, org=settings.influx_org)
    except Exception as e:
        logger.error(f"InfluxDB history query failure: {e}")

    pivoted_points = {}
    for table in tables:
        for record in table.records:
            sensor_code = record.values.get("sensor_code") or "UNKNOWN"
            meta = sensor_meta.get(sensor_code, {})
            sensor_type = record.values.get("sensor_type") or meta.get("sensor_type") or "sensor"
            ts = record.get_time()
            ts_utc = _parse_ts_utc(ts)
            field = record.get_field()
            val = record.get_value()

            pkey = (sensor_code, ts_utc.isoformat())
            if pkey not in pivoted_points:
                pivoted_points[pkey] = {
                    "sensor_code": sensor_code,
                    "sensor_name": meta.get("sensor_name"),
                    "sensor_type": sensor_type,
                    "unit": meta.get("unit"),
                    "data_type": meta.get("data_type"),
                    "timestamp": ts_utc,
                }
            pivoted_points[pkey][field] = val

    if not pivoted_points:
        try:
            r = get_redis_client()
            keys = r.keys(f"telemetry:history:{device_id}:*")
            for k in keys:
                hist_items = r.lrange(k, 0, 99)
                for item_bytes in hist_items:
                    item_data = json.loads(item_bytes)
                    s_code = item_data.get("sensor_code", "UNKNOWN")
                    meta = sensor_meta.get(s_code, {})
                    s_type = item_data.get("sensor_type") or meta.get("sensor_type") or "sensor"
                    ts_utc = _parse_ts_utc(item_data.get("timestamp"))

                    if sensor_codes and s_code not in sensor_codes:
                        continue

                    pkey = (s_code, ts_utc.isoformat())
                    if pkey not in pivoted_points:
                        pivoted_points[pkey] = {
                            "sensor_code": s_code,
                            "sensor_name": item_data.get("sensor_name") or meta.get("sensor_name"),
                            "sensor_type": s_type,
                            "unit": item_data.get("unit") if item_data.get("unit") is not None else meta.get("unit"),
                            "data_type": item_data.get("data_type") or meta.get("data_type"),
                            "value": item_data.get("value"),
                            "raw_value": item_data.get("raw_value"),
                            "timestamp": ts_utc,
                            "event_id": item_data.get("event_id"),
                        }
        except Exception as r_err:
            logger.warning(f"Redis history fallback query failed: {r_err}")

    items = []
    for read in pivoted_points.values():
        code = read.get("sensor_code") or "UNKNOWN"
        meta = sensor_meta.get(code, {})
        stype = read.get("sensor_type") or meta.get("sensor_type") or "sensor"
        val = read.get("value")
        if val is None:
            val = read.get("raw_value", 0)
        raw_val = read.get("raw_value")
        if raw_val is None:
            raw_val = val

        items.append(
            TelemetryPointResponse(
                sensor_code=code,
                sensor_name=read.get("sensor_name") or meta.get("sensor_name"),
                sensor_type=stype,
                unit=read.get("unit") if read.get("unit") is not None else meta.get("unit"),
                data_type=read.get("data_type") or meta.get("data_type"),
                value=val,
                raw_value=raw_val,
                timestamp=read["timestamp"],
                event_id=read.get("event_id"),
            )
        )

    items.sort(key=lambda x: (_parse_ts_utc(x.timestamp), x.sensor_code))

    return TelemetryHistoryResponse(
        device_id=device_id,
        sensor_codes=sensor_codes or list({item.sensor_code for item in items}),
        total_points=len(items),
        items=items,
    )


# ---------------------------------------------------------------------------
# POST /devices/{device_id}/telemetry — Ingest Telemetry
# ---------------------------------------------------------------------------

@router.post(
    "/devices/{device_id}/telemetry",
    response_model=TelemetryIngestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Ingest authenticated device telemetry",
)
def ingest_telemetry_http(
    device_id: str,
    payload: TelemetryIngestRequest,
    authenticated_device: Device = Depends(get_authenticated_device),
    db: Session = Depends(get_db),
) -> TelemetryIngestResponse:

    # 1. Credential must belong to the device in the URL
    if authenticated_device.id != device_id:
        TelemetryIngestService.record_device_error(
            authenticated_device.id,
            source="HTTP",
            error=f"Credential mismatch for device URL '{device_id}'.",
            gateway_id=authenticated_device.gateway_id,
            is_auth_error=True,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Device credential is not authorized for this device.",
        )

    outcome = TelemetryIngestService.ingest_device_telemetry(
        db,
        authenticated_device,
        sensor_code=payload.sensor,
        value=payload.value,
        timestamp=payload.timestamp,
        event_id=payload.event_id,
        source="HTTP",
        read_ok=payload.read_ok,
        quality=payload.quality,
    )

    return TelemetryIngestResponse(
        status=outcome.status,
        message=outcome.message,
        device_id=outcome.device_id,
        sensor_code=outcome.sensor_code,
        event_id=outcome.event_id,
        stream_id=outcome.stream_id,
        timestamp=outcome.timestamp,
        enqueued=outcome.enqueued,
        downstream_persisted=outcome.downstream_persisted,
        duplicate=outcome.duplicate,
    )


@router.post(
    "/devices/{device_id}/heartbeat",
    response_model=DeviceHeartbeatResponse,
    status_code=status.HTTP_200_OK,
    summary="Record authenticated device heartbeat and optional edge metrics",
)
def ingest_device_heartbeat_http(
    device_id: str,
    payload: DeviceHeartbeatRequest | None = None,
    authenticated_device: Device = Depends(get_authenticated_device),
    db: Session = Depends(get_db),
) -> DeviceHeartbeatResponse:
    if authenticated_device.id != device_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Device credential is not authorized for this device.",
        )

    req = payload or DeviceHeartbeatRequest()
    proto = (req.protocol or authenticated_device.connectivity_protocol or "HTTP").upper()
    if proto not in {"HTTP", "MQTT", "COAP", "WEBSOCKET"}:
        proto = "HTTP"

    edge_stats = req.model_dump(exclude_none=True)
    ts = TelemetryIngestService.record_device_heartbeat(
        db,
        authenticated_device,
        source=proto,
        edge_stats=edge_stats,
    )
    return DeviceHeartbeatResponse(
        status="ok",
        device_id=authenticated_device.id,
        protocol=proto,
        timestamp=ts,
    )


@router.post(
    "/devices/{device_id}/southbound-status",
    response_model=DeviceSouthboundStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Report independent southbound equipment connectivity and polling health",
)
def report_device_southbound_status(
    device_id: str,
    payload: DeviceSouthboundStatusRequest,
    authenticated_device: Device = Depends(get_authenticated_device),
    db: Session = Depends(get_db),
) -> DeviceSouthboundStatusResponse:
    if authenticated_device.id != device_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Device credential is not authorized for this device.",
        )

    res = TelemetryIngestService.record_southbound_status(
        db,
        authenticated_device,
        southbound_protocol=payload.southbound_protocol,
        state=payload.state,
        read_ok=payload.read_ok,
        host=payload.host,
        port=payload.port,
        unit_id=payload.unit_id,
        error=payload.error,
        latency_ms=payload.latency_ms,
        successful_reads=payload.successful_reads,
        failed_reads=payload.failed_reads,
        timestamp=payload.timestamp,
        advance_northbound=True,
        uplink_protocol=payload.uplink_protocol or authenticated_device.gateway_transport_protocol or "HTTP",
    )
    return DeviceSouthboundStatusResponse(
        status="ok",
        device_id=res["device_id"],
        southbound_protocol=res["southbound_protocol"],
        southbound_state=res["southbound_state"],
        northbound_protocol=res["northbound_protocol"],
        timestamp=res["timestamp"],
    )


@router.get(
    "/devices/{device_id}/modbus-profile",
    summary="Fetch authoritative Modbus TCP register mappings and uplink settings using X-Device-Key",
)
def get_device_modbus_profile(
    device_id: str,
    authenticated_device: Device = Depends(get_authenticated_device),
    db: Session = Depends(get_db),
) -> dict:
    if authenticated_device.id != device_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Device credential is not authorized for this device.",
        )
    TelemetryIngestService.ensure_device_and_gateway_active(db, authenticated_device, source="MQTT")
    from app.modules.devices.services.protocol_config_service import ProtocolConfigService
    return ProtocolConfigService.get_industrial_profile(db, authenticated_device.id)


@router.post(
    "/devices/{device_id}/coap-session",
    status_code=status.HTTP_201_CREATED,
    summary="Issue an ephemeral authenticated CoAP session over HTTPS",
)
def create_coap_session(
    device_id: str,
    authenticated_device: Device = Depends(get_authenticated_device),
    db: Session = Depends(get_db),
) -> dict:
    if authenticated_device.id != device_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Device credential is not authorized for this device.",
        )

    TelemetryIngestService.ensure_device_and_gateway_active(db, authenticated_device, source="COAP")
    session = CoapSessionService.issue_session(authenticated_device)
    return {
        "session_id": session.session_id,
        "session_key": session.session_key,
        "device_id": session.device_id,
        "gateway_id": session.gateway_id,
        "expires_in": session.expires_in,
        "expires_at": session.expires_at.isoformat(),
        "coap_port": 5683,
        "resource_uri": "/telemetry",
        "heartbeat_uri": "/heartbeat",
        "auth_modes": ["hmac-sha256", "aes-256-gcm"],
        "dtls_supported": is_dtls_supported(),
    }


@router.post(
    "/devices/{device_id}/ws-ticket",
    status_code=status.HTTP_201_CREATED,
    summary="Issue a short-lived one-time WebSocket ticket for device telemetry ingestion",
)
def create_device_ws_ticket(
    device_id: str,
    authenticated_device: Device = Depends(get_authenticated_device),
    db: Session = Depends(get_db),
) -> dict:
    if authenticated_device.id != device_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Device credential is not authorized for this device.",
        )

    gateway = TelemetryIngestService.ensure_device_and_gateway_active(
        db,
        authenticated_device,
        source="WEBSOCKET",
    )
    ticket = DeviceWebSocketTicketService.create(
        device_id=authenticated_device.id,
        gateway_id=gateway.id,
    )
    return {
        "ticket": ticket,
        "expires_in": TICKET_TTL_SECONDS,
        "device_id": authenticated_device.id,
        "ws_path": f"/api/v1/telemetry/ws/devices/{authenticated_device.id}",
    }


# ---------------------------------------------------------------------------
# GET /devices/{device_id}/telemetry/latest — Device Latest Telemetry
# ---------------------------------------------------------------------------

@router.get(
    "/devices/{device_id}/telemetry/latest",
    response_model=list[TelemetryLatestResponse],
    summary="Get latest telemetry for device",
    description="Fetch the most recent reading for each active sensor of an authorized device.",
)
def get_latest_telemetry(
    device_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> list[TelemetryLatestResponse]:
    # Security check FIRST
    device = TenantGuard.device(db, device_id, scope)
    return _query_latest_telemetry_by_device_id(device.id, db=db)


# ---------------------------------------------------------------------------
# GET /devices/{device_id}/telemetry/history — Device Telemetry History
# ---------------------------------------------------------------------------

@router.get(
    "/devices/{device_id}/telemetry/history",
    response_model=TelemetryHistoryResponse,
    summary="Get telemetry history for device",
    description="Query historical time-series data for an authorized device.",
)
def get_telemetry_history(
    device_id: str,
    start_time: str = Query("-24h", description="Start time range (e.g. -24h, -30d or ISO timestamp)"),
    end_time: str = Query("now()", description="End time range (e.g. now() or ISO timestamp)"),
    sensor_codes: Optional[list[str]] = Query(None, description="Filter for specific sensor codes"),
    aggregation: Optional[AggregationFunction] = Query(None, description="Window aggregation function"),
    window: Optional[str] = Query(None, description="Aggregation window duration (e.g. 1m, 1h)"),
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TelemetryHistoryResponse:
    # Security check FIRST
    device = TenantGuard.device(db, device_id, scope)

    authorized_codes = []
    if sensor_codes:
        for code_or_id in sensor_codes:
            stmt = select(Sensor).where(
                Sensor.device_id == device.id,
                or_(Sensor.code == code_or_id, Sensor.id == code_or_id)
            )
            s_obj = db.scalar(stmt)
            if not s_obj:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Sensor '{code_or_id}' not found under device in user scope.",
                )
            authorized_codes.append(s_obj.code)

    return _query_history_telemetry(
        device_id=device.id,
        sensor_codes=authorized_codes if sensor_codes else None,
        start_time=start_time,
        end_time=end_time,
        aggregation=aggregation,
        window=window,
        db=db,
    )


# ---------------------------------------------------------------------------
# GET /sensors/{sensor_id}/telemetry/latest — Sensor Latest Telemetry
# ---------------------------------------------------------------------------

@router.get(
    "/sensors/{sensor_id}/telemetry/latest",
    response_model=list[TelemetryLatestResponse],
    summary="Get latest telemetry for sensor",
)
def get_sensor_latest_telemetry(
    sensor_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> list[TelemetryLatestResponse]:
    # Security check FIRST
    sensor = TenantGuard.sensor(db, sensor_id, scope)

    all_readings = _query_latest_telemetry_by_device_id(sensor.device_id, db=db)
    return [r for r in all_readings if r.sensor_code == sensor.code]


# ---------------------------------------------------------------------------
# GET /sensors/{sensor_id}/telemetry/history — Sensor Telemetry History
# ---------------------------------------------------------------------------

@router.get(
    "/sensors/{sensor_id}/telemetry/history",
    response_model=TelemetryHistoryResponse,
    summary="Get telemetry history for sensor",
)
def get_sensor_telemetry_history(
    sensor_id: str,
    start_time: str = Query("-24h", description="Start time range"),
    end_time: str = Query("now()", description="End time range"),
    aggregation: Optional[AggregationFunction] = Query(None),
    window: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> TelemetryHistoryResponse:
    # Security check FIRST
    sensor = TenantGuard.sensor(db, sensor_id, scope)

    return _query_history_telemetry(
        device_id=sensor.device_id,
        sensor_codes=[sensor.code],
        start_time=start_time,
        end_time=end_time,
        aggregation=aggregation,
        window=window,
        db=db,
    )


# ---------------------------------------------------------------------------
# POST /telemetry/ws-ticket — Generate WebSocket Ticket
# ---------------------------------------------------------------------------

@router.post(
    "/telemetry/ws-ticket",
    response_model=TelemetryWebSocketTicketResponse,
    summary="Create short-lived ticket for WebSocket connection",
)
def create_telemetry_ws_ticket(
    payload: TelemetryWebSocketTicketRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> TelemetryWebSocketTicketResponse:
    target_id = payload.sensor_id

    resolved_id = None
    try:
        sensor = TenantGuard.sensor(db, target_id, scope)
        resolved_id = sensor.id
    except HTTPException:
        try:
            device = TenantGuard.device(db, target_id, scope)
            resolved_id = device.id
        except HTTPException:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Sensor or device not found in user organization scope.",
            )

    ticket = WebSocketTicketService.create(
        user_id=current_user.id,
        sensor_id=resolved_id,
    )

    return TelemetryWebSocketTicketResponse(
        ticket=ticket,
        expires_in=TICKET_TTL_SECONDS,
    )


# ---------------------------------------------------------------------------
# WebSockets — Authenticated via Ticket (No long-lived DB Session)
# ---------------------------------------------------------------------------

@router.websocket("/ws/telemetry/{sensor_id}")
async def telemetry_sensor_websocket(
    websocket: WebSocket,
    sensor_id: str,
):
    ticket = websocket.query_params.get("ticket")
    if not ticket:
        await websocket.close(code=4401)
        return

    auth = WebSocketTicketService.consume(ticket)
    if not auth:
        await websocket.close(code=4401)
        return

    if auth.get("sensor_id") != sensor_id:
        await websocket.close(code=4403)
        return

    await websocket.accept()
    logger.info(f"WebSocket client connected for sensor stream: {sensor_id}")

    r = get_redis_client()
    pubsub = r.pubsub()
    pubsub.subscribe(f"telemetry:stream:{sensor_id}")

    try:
        while True:
            msg = pubsub.get_message(ignore_subscribe_messages=True, timeout=0)
            if msg:
                data = msg["data"]
                if isinstance(data, bytes):
                    data = data.decode("utf-8")
                await websocket.send_text(data)
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        logger.info(f"WebSocket client disconnected from sensor stream: {sensor_id}")
    finally:
        pubsub.unsubscribe(f"telemetry:stream:{sensor_id}")
        pubsub.close()


@router.websocket("/devices/{device_id}/telemetry/stream")
async def websocket_telemetry_stream(
    websocket: WebSocket,
    device_id: str,
):
    ticket = websocket.query_params.get("ticket")
    if not ticket:
        await websocket.close(code=4401)
        return

    auth = WebSocketTicketService.consume(ticket)
    if not auth:
        await websocket.close(code=4401)
        return

    if auth.get("sensor_id") != device_id:
        await websocket.close(code=4403)
        return

    await websocket.accept()
    logger.info(f"WebSocket client connected to telemetry stream for device: {device_id}")

    r = get_redis_client()
    pubsub = r.pubsub()
    pubsub.subscribe(f"telemetry:stream:{device_id}")

    try:
        while True:
            msg = pubsub.get_message(ignore_subscribe_messages=True, timeout=0)
            if msg:
                data = msg["data"]
                if isinstance(data, bytes):
                    data = data.decode("utf-8")
                await websocket.send_text(data)
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        logger.info(f"WebSocket client disconnected from telemetry stream for device: {device_id}")
    finally:
        pubsub.unsubscribe(f"telemetry:stream:{device_id}")
        pubsub.close()


# ---------------------------------------------------------------------------
# Device-Scoped Authenticated WebSocket Telemetry Ingestion (Separate from Dashboard Streams)
# ---------------------------------------------------------------------------

def _open_ws_db_session(websocket: WebSocket) -> tuple[Session, object | None]:
    fastapi_app = websocket.scope.get("app")
    override = fastapi_app.dependency_overrides.get(get_db) if fastapi_app is not None else None
    if override is not None:
        dep_obj = override()
        if hasattr(dep_obj, "__next__"):
            return next(dep_obj), dep_obj
        return dep_obj, None
    return SessionLocal(), None


def _close_ws_db_session(db: Session, dep_obj: object | None) -> None:
    if dep_obj is not None and hasattr(dep_obj, "close"):
        try:
            dep_obj.close()
            return
        except Exception:
            pass
    try:
        db.close()
    except Exception:
        pass


def _extract_ws_device_key(websocket: WebSocket) -> str | None:
    raw_header = websocket.headers.get("x-device-key")
    if raw_header and raw_header.strip():
        return raw_header.strip()
    auth_header = websocket.headers.get("authorization")
    if auth_header:
        parts = auth_header.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() in {"devicekey", "bearer"} and parts[1].strip():
            return parts[1].strip()
    return None


def _register_device_ws_session(device_id: str, session_id: str) -> None:
    try:
        r = get_redis_client()
        r.hset(
            f"localiot:device:{device_id}:ws_sessions",
            session_id,
            json.dumps({"session_id": session_id, "connected_at": datetime.now(timezone.utc).isoformat()}),
        )
        r.expire(f"localiot:device:{device_id}:ws_sessions", 86400)
    except Exception:
        pass


def _unregister_device_ws_session(device_id: str, session_id: str) -> None:
    try:
        r = get_redis_client()
        r.hdel(f"localiot:device:{device_id}:ws_sessions", session_id)
    except Exception:
        pass


@router.websocket("/telemetry/ws/devices/{device_id}")
async def device_telemetry_ingest_websocket(
    websocket: WebSocket,
    device_id: str,
):
    """
    Device-scoped authenticated WebSocket telemetry & heartbeat ingestion endpoint.
    Completely separate from user dashboard streaming endpoints.
    Supports X-Device-Key / Authorization header or one-time device ticket (?ticket=...).
    """
    # Reject raw credentials passed in query params
    if websocket.query_params.get("api_key") or websocket.query_params.get("key") or websocket.query_params.get("x-device-key"):
        await websocket.close(code=4401)
        return

    ticket = websocket.query_params.get("ticket")
    raw_device_key = _extract_ws_device_key(websocket)

    gateway_id: str | None = None
    db, dep_obj = _open_ws_db_session(websocket)
    try:
        if raw_device_key:
            try:
                parse_device_key(raw_device_key)
                auth_device = DeviceAuthenticator().authenticate(db, raw_device_key, protocol="WEBSOCKET")
            except HTTPException:
                TelemetryIngestService.record_device_error(
                    device_id,
                    source="WEBSOCKET",
                    error="Invalid WebSocket X-Device-Key credential.",
                    is_auth_error=True,
                )
                await websocket.close(code=4401)
                return

            if auth_device.id != device_id:
                TelemetryIngestService.record_device_error(
                    auth_device.id,
                    source="WEBSOCKET",
                    error=f"Device key is not authorized for target device '{device_id}'.",
                    gateway_id=auth_device.gateway_id,
                    is_auth_error=True,
                )
                await websocket.close(code=4403)
                return
            device = auth_device
        elif ticket:
            ticket_auth = DeviceWebSocketTicketService.consume(ticket)
            if not ticket_auth:
                TelemetryIngestService.record_device_error(
                    device_id,
                    source="WEBSOCKET",
                    error="Invalid or expired device WebSocket ticket.",
                    is_auth_error=True,
                )
                await websocket.close(code=4401)
                return
            if ticket_auth.get("device_id") != device_id:
                TelemetryIngestService.record_device_error(
                    device_id,
                    source="WEBSOCKET",
                    error="Device WebSocket ticket does not match requested device.",
                    gateway_id=ticket_auth.get("gateway_id"),
                    is_auth_error=True,
                )
                await websocket.close(code=4403)
                return
            device = db.get(Device, device_id)
            if not device:
                await websocket.close(code=4401)
                return
        else:
            await websocket.close(code=4401)
            return

        try:
            gateway = TelemetryIngestService.ensure_device_and_gateway_active(db, device, source="WEBSOCKET")
        except HTTPException as exc:
            TelemetryIngestService.record_device_error(
                device.id,
                source="WEBSOCKET",
                error=str(exc.detail),
                gateway_id=device.gateway_id,
                is_auth_error=True,
            )
            await websocket.close(code=4403)
            return

        gateway_id = str(gateway.id)
    finally:
        _close_ws_db_session(db, dep_obj)

    session_id = f"wsdev_{uuid.uuid4().hex[:12]}"
    await websocket.accept()
    register_gateway_ws_session(gateway_id, session_id, direction="inbound", device_id=device_id)
    _register_device_ws_session(device_id, session_id)
    logger.info(f"Device WebSocket ingestion connected: device={device_id}, session={session_id}")

    try:
        await websocket.send_text(
            json.dumps(
                {
                    "type": "connected",
                    "session_id": session_id,
                    "device_id": device_id,
                    "server_time": datetime.now(timezone.utc).isoformat(),
                }
            )
        )

        while True:
            raw_text = await websocket.receive_text()
            try:
                msg = json.loads(raw_text)
            except Exception as exc:
                TelemetryIngestService.record_device_error(
                    device_id,
                    source="WEBSOCKET",
                    error=f"Malformed JSON frame: {exc}",
                    gateway_id=gateway_id,
                )
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "error",
                            "status": "Rejected",
                            "code": 400,
                            "retryable": False,
                            "error": "Malformed JSON WebSocket frame.",
                        }
                    )
                )
                continue

            if not isinstance(msg, dict):
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "error",
                            "status": "Rejected",
                            "code": 400,
                            "retryable": False,
                            "error": "WebSocket frame must be a JSON object.",
                        }
                    )
                )
                continue

            msg_type = str(msg.get("type") or ("telemetry" if "sensor" in msg else "")).strip().lower()

            if msg_type in {"heartbeat", "ping"}:
                msg_db, msg_dep = _open_ws_db_session(websocket)
                try:
                    dev_obj = msg_db.get(Device, device_id)
                    if not dev_obj:
                        await websocket.close(code=4403)
                        break
                    edge_stats = msg.get("stats") if isinstance(msg.get("stats"), dict) else msg
                    hb_ts = TelemetryIngestService.record_device_heartbeat(
                        msg_db,
                        dev_obj,
                        source="WEBSOCKET",
                        edge_stats=edge_stats,
                    )
                    _register_device_ws_session(device_id, session_id)
                    await websocket.send_text(
                        json.dumps(
                            {
                                "type": "heartbeat_ack",
                                "status": "ok",
                                "device_id": device_id,
                                "seq": msg.get("seq"),
                                "server_time": hb_ts.isoformat(),
                            }
                        )
                    )
                except HTTPException as exc:
                    await websocket.send_text(
                        json.dumps(
                            {
                                "type": "error",
                                "status": "Rejected",
                                "code": exc.status_code,
                                "retryable": False,
                                "error": str(exc.detail),
                            }
                        )
                    )
                    if exc.status_code in (401, 403):
                        await websocket.close(code=4403)
                        break
                finally:
                    _close_ws_db_session(msg_db, msg_dep)
                continue

            if msg_type == "telemetry":
                claimed_device = msg.get("device_id") or msg.get("device")
                if claimed_device and str(claimed_device) != device_id:
                    TelemetryIngestService.record_device_error(
                        device_id,
                        source="WEBSOCKET",
                        error=f"Payload device '{claimed_device}' does not match session device '{device_id}'.",
                        gateway_id=gateway_id,
                        is_auth_error=True,
                    )
                    await websocket.send_text(
                        json.dumps(
                            {
                                "type": "telemetry_ack",
                                "status": "Rejected",
                                "code": 403,
                                "retryable": False,
                                "event_id": msg.get("event_id"),
                                "error": "Payload device does not match authenticated WebSocket session.",
                            }
                        )
                    )
                    continue

                sensor_code = msg.get("sensor")
                if not isinstance(sensor_code, str) or not sensor_code.strip() or "value" not in msg or msg["value"] is None:
                    TelemetryIngestService.record_device_error(
                        device_id,
                        source="WEBSOCKET",
                        error="WebSocket telemetry requires non-empty 'sensor' and 'value'.",
                        gateway_id=gateway_id,
                    )
                    await websocket.send_text(
                        json.dumps(
                            {
                                "type": "telemetry_ack",
                                "status": "Rejected",
                                "code": 422,
                                "retryable": False,
                                "event_id": msg.get("event_id"),
                                "error": "WebSocket telemetry requires non-empty 'sensor' and 'value'.",
                            }
                        )
                    )
                    continue

                msg_db, msg_dep = _open_ws_db_session(websocket)
                try:
                    dev_obj = msg_db.get(Device, device_id)
                    if not dev_obj:
                        await websocket.close(code=4403)
                        break

                    outcome = TelemetryIngestService.ingest_device_telemetry(
                        msg_db,
                        dev_obj,
                        sensor_code=sensor_code.strip(),
                        value=msg["value"],
                        timestamp=msg.get("timestamp"),
                        event_id=msg.get("event_id"),
                        source="WEBSOCKET",
                        read_ok=msg.get("read_ok"),
                        quality=msg.get("quality"),
                    )
                    await websocket.send_text(
                        json.dumps(
                            {
                                "type": "telemetry_ack",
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
                            }
                        )
                    )
                except HTTPException as exc:
                    await websocket.send_text(
                        json.dumps(
                            {
                                "type": "telemetry_ack",
                                "status": "Rejected",
                                "code": exc.status_code,
                                "retryable": exc.status_code in (429, 500, 503),
                                "event_id": msg.get("event_id"),
                                "error": str(exc.detail),
                            }
                        )
                    )
                    if exc.status_code == 403 and "inactive" in str(exc.detail).lower():
                        await websocket.close(code=4403)
                        break
                finally:
                    _close_ws_db_session(msg_db, msg_dep)
                continue

            await websocket.send_text(
                json.dumps(
                    {
                        "type": "error",
                        "status": "Rejected",
                        "code": 400,
                        "retryable": False,
                        "event_id": msg.get("event_id"),
                        "error": f"Unsupported WebSocket message type '{msg_type}'. Expected 'telemetry' or 'heartbeat'.",
                    }
                )
            )
    except WebSocketDisconnect:
        logger.info(f"Device WebSocket ingestion disconnected: device={device_id}, session={session_id}")
    finally:
        if gateway_id:
            unregister_gateway_ws_session(gateway_id, session_id)
        _unregister_device_ws_session(device_id, session_id)
