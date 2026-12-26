"""
app/modules/devices/services/protocol_config_service.py

Manages typed DeviceProtocolConfig records stored separately from device identity.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.redis import get_redis_client
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_credential import DeviceCredential
from app.modules.devices.models.device_protocol_config import DeviceProtocolConfig
from app.modules.devices.schemas.protocol_config import (
    DeviceProtocolConfigResponse,
    DeviceProtocolConfigUpsertRequest,
    DeviceProtocolRuntimeResponse,
    PROTOCOL_SCHEMA_MAP,
    ProtocolValidationResponse,
    sanitize_protocol_config_dict,
)
from app.modules.devices.services.protocol_adapter_registry import get_protocol_adapter_status
from app.modules.gateways.models.gateway import Gateway
from app.modules.gateways.services.connection_verifier import (
    ACTIVE_ADMIN_STATUSES,
    DEFAULT_HEARTBEAT_WINDOW_SECONDS,
    _read_modbus_tcp_registers,
    _validate_target_host,
    get_gateway_activity,
    get_gateway_auth_failure,
)
from app.modules.sensors.models.sensor import Sensor
from app.modules.telemetry.services.coap_session_service import is_dtls_supported
from app.modules.telemetry.services.telemetry_ingest_service import TelemetryIngestService


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ProtocolConfigService:
    @staticmethod
    def _get_device_or_404(db: Session, device_id: str) -> Device:
        device = db.get(Device, device_id)
        if not device:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Device not found",
            )
        return device

    @staticmethod
    def _default_config_for_device(db: Session, device: Device) -> DeviceProtocolConfigResponse:
        proto = (device.connectivity_protocol or "MQTT").upper()
        adapter_status = get_protocol_adapter_status(proto)
        primary_cred = db.execute(
            select(DeviceCredential)
            .where(
                DeviceCredential.device_id == device.id,
                DeviceCredential.is_active == True,  # noqa: E712
            )
            .order_by(DeviceCredential.created_at.asc())
        ).scalars().first()

        default_cfg: dict[str, Any] = {}
        if proto == "MQTT":
            default_cfg = {
                "broker_host": "localhost",
                "broker_port": 8883,
                "use_tls": True,
                "client_id": device.id,
                "username": device.id,
                "telemetry_topic": f"localiot/v1/devices/{device.id}/telemetry",
                "command_topic": f"localiot/v1/devices/{device.id}/commands/+",
                "qos": 1,
                "keepalive_seconds": 60,
            }
        elif proto == "HTTP":
            default_cfg = {
                "request_path": f"/api/v1/devices/{device.id}/telemetry",
                "auth_method": "api_key_header",
                "use_tls": True,
                "verify_tls": True,
                "reporting_interval_sec": 10,
                "timeout_sec": 10,
                "retry_max_attempts": 3,
                "heartbeat_interval_sec": 30,
            }
        elif proto == "COAP":
            default_cfg = {
                "host": "localhost",
                "udp_port": 5683,
                "resource_uri": "/telemetry",
                "security_mode": "session_hmac",
                "message_type": "CON",
                "session_bootstrap_path": f"/api/v1/devices/{device.id}/coap-session",
                "ack_timeout_sec": 2.0,
                "max_retransmits": 4,
                "reporting_interval_sec": 10,
                "heartbeat_interval_sec": 30,
            }
        elif proto == "WEBSOCKET":
            default_cfg = {
                "endpoint_url": f"wss://localhost/api/v1/telemetry/ws/devices/{device.id}",
                "direction": "inbound",
                "auth_method": "ticket",
                "reconnect_interval_sec": 5,
                "verify_tls": True,
                "heartbeat_interval_sec": 30,
                "ack_timeout_sec": 5,
            }
        elif proto == "MODBUS_TCP":
            sensors = db.execute(
                select(Sensor).where(Sensor.device_id == device.id, Sensor.is_active == True)  # noqa: E712
            ).scalars().all()
            reg_map = []
            for s in sensors:
                rm = s.register_mapping
                if rm:
                    reg_map.append(
                        {
                            "name": s.code,
                            "sensor_code": s.code,
                            "unit_id": rm.get("unit_id", 1),
                            "function_code": rm.get("function_code", 3),
                            "address": rm.get("register_address", 0),
                            "register_offset": rm.get("register_offset", 0),
                            "count": rm.get("register_count", 1),
                            "data_type": rm.get("data_type", "uint16"),
                            "word_order": rm.get("word_order", "big"),
                            "byte_order": rm.get("byte_order", "big"),
                            "unit": s.unit,
                            "scale": rm.get("scale", 1.0),
                            "offset": rm.get("offset", 0.0),
                            "polling_interval_sec": rm.get("polling_interval_sec"),
                        }
                    )
            default_cfg = {
                "host": device.ip_address or "150.50.170.1",
                "port": 502,
                "unit_id": 1,
                "function_code": 3,
                "register_map": reg_map,
                "polling_interval_sec": 5,
                "timeout_ms": 2000,
                "retries": 2,
                "uplink_protocol": device.gateway_transport_protocol or "MQTT",
            }

        return DeviceProtocolConfigResponse(
            device_id=device.id,
            protocol=proto,
            communication_mode=device.communication_mode or ("POLLING" if proto in {"MODBUS_TCP", "MODBUS_RTU", "OPC_UA"} else "PUSH"),
            gateway_transport_protocol=device.gateway_transport_protocol,
            credential_ref=primary_cred.key_id if primary_cred else None,
            config=default_cfg,
            adapter_status=adapter_status,
            last_validated_at=None,
            last_validation_status="UNCONFIGURED",
            last_validation_message="No explicit protocol configuration saved yet.",
            updated_at=None,
        )

    @classmethod
    def get_protocol_config(cls, db: Session, device_id: str) -> DeviceProtocolConfigResponse:
        device = cls._get_device_or_404(db, device_id)
        row = db.execute(
            select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == device_id)
        ).scalar_one_or_none()

        if not row:
            return cls._default_config_for_device(db, device)

        try:
            raw_cfg = json.loads(row.config_json) if row.config_json else {}
        except Exception:
            raw_cfg = {}

        return DeviceProtocolConfigResponse(
            device_id=row.device_id,
            protocol=row.protocol,
            communication_mode=row.communication_mode,
            gateway_transport_protocol=device.gateway_transport_protocol,
            credential_ref=row.credential_ref,
            config=sanitize_protocol_config_dict(raw_cfg if isinstance(raw_cfg, dict) else {}),
            adapter_status=get_protocol_adapter_status(row.protocol),
            last_validated_at=row.last_validated_at,
            last_validation_status=row.last_validation_status,
            last_validation_message=row.last_validation_message,
            updated_at=row.updated_at,
        )

    @staticmethod
    def _unsupported_features_for_protocol(protocol: str) -> list[str]:
        proto = (protocol or "").upper()
        if proto == "HTTP":
            return ["mtls", "bearer_ref", "basic_ref", "none"]
        if proto == "COAP":
            unsupported = []
            if not is_dtls_supported():
                unsupported.append("dtls_cert")
            return unsupported
        if proto == "WEBSOCKET":
            return ["bearer_ref", "none", "outbound"]
        if proto in {"MODBUS_TCP", "MODBUS_RTU", "OPC_UA"}:
            return ["runtime_polling", "live_connection"]
        return []

    @classmethod
    def _validate_runtime_feature_support(cls, protocol: str, config: dict[str, Any]) -> tuple[bool, str | None]:
        proto = (protocol or "").upper()
        if proto == "HTTP":
            auth_method = config.get("auth_method", "api_key_header")
            if auth_method != "api_key_header":
                return (
                    False,
                    f"HTTP auth_method '{auth_method}' is disabled; only 'api_key_header' (X-Device-Key) is operational.",
                )
        elif proto == "COAP":
            sec_mode = config.get("security_mode", "session_hmac")
            if sec_mode == "dtls_cert" and not is_dtls_supported():
                return (
                    False,
                    "CoAP security_mode 'dtls_cert' is unavailable because DTLSSocket is not installed; use 'session_hmac' or 'session_aead'.",
                )
            if sec_mode == "no_sec":
                return (
                    False,
                    "Unprotected CoAP ('no_sec') is disabled for authenticated telemetry; use 'session_hmac' or 'session_aead'.",
                )
        elif proto == "WEBSOCKET":
            auth_method = config.get("auth_method", "ticket")
            if auth_method not in {"ticket", "api_key_header"}:
                return (
                    False,
                    f"WebSocket auth_method '{auth_method}' is disabled; use 'ticket' or 'api_key_header'.",
                )
            direction = config.get("direction", "inbound")
            if direction == "outbound":
                return (
                    False,
                    "Device-initiated inbound/bidirectional WebSocket ingestion is supported; outbound device server polling is not enabled.",
                )
        return True, None

    @classmethod
    def upsert_protocol_config(
        cls,
        db: Session,
        device_id: str,
        payload: DeviceProtocolConfigUpsertRequest,
    ) -> DeviceProtocolConfigResponse:
        device = cls._get_device_or_404(db, device_id)
        adapter_status = get_protocol_adapter_status(payload.protocol)
        now = _utc_now_naive()

        sanitized_cfg = sanitize_protocol_config_dict(payload.config)
        feature_ok, feature_msg = cls._validate_runtime_feature_support(payload.protocol, sanitized_cfg)
        if not feature_ok:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=feature_msg or "Unsupported protocol option selected.",
            )

        validation_status = (
            "VALIDATED" if adapter_status.runtime_operational else "CONFIG_VALID_ADAPTER_INACTIVE"
        )
        validation_message = (
            f"{payload.protocol} configuration validated and adapter is operational."
            if adapter_status.runtime_operational
            else adapter_status.message
        )

        row = db.execute(
            select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == device_id)
        ).scalar_one_or_none()

        if row is None:
            row = DeviceProtocolConfig(
                device_id=device_id,
                protocol=payload.protocol,
                communication_mode=payload.communication_mode,
                credential_ref=payload.credential_ref,
                config_json=json.dumps(sanitized_cfg),
                last_validated_at=now,
                last_validation_status=validation_status,
                last_validation_message=validation_message,
            )
            db.add(row)
        else:
            row.protocol = payload.protocol
            row.communication_mode = payload.communication_mode
            row.credential_ref = payload.credential_ref
            row.config_json = json.dumps(sanitized_cfg)
            row.last_validated_at = now
            row.last_validation_status = validation_status
            row.last_validation_message = validation_message

        # Sync primary device classification connectivity fields when not SSH-only override
        if payload.protocol != "SSH":
            device.connectivity_protocol = payload.protocol
            device.communication_mode = payload.communication_mode

        if payload.protocol == "MODBUS_TCP":
            uplink = sanitized_cfg.get("uplink_protocol")
            if uplink in {"MQTT", "HTTP", "COAP", "WEBSOCKET"}:
                device.gateway_transport_protocol = uplink
            elif not device.gateway_transport_protocol:
                gw = db.get(Gateway, device.gateway_id)
                gw_proto = (gw.protocol or "MQTT").upper() if gw else "MQTT"
                device.gateway_transport_protocol = gw_proto if gw_proto in {"MQTT", "HTTP", "COAP", "WEBSOCKET"} else "MQTT"

            # Sync per-sensor register mappings onto matching Sensor rows when provided
            reg_map = sanitized_cfg.get("register_map") or []
            if isinstance(reg_map, list) and reg_map:
                sensors = db.execute(
                    select(Sensor).where(Sensor.device_id == device.id, Sensor.is_active == True)  # noqa: E712
                ).scalars().all()
                by_code = {s.code.strip().lower(): s for s in sensors}
                default_unit_id = int(sanitized_cfg.get("unit_id") or 1)
                default_fc = int(sanitized_cfg.get("function_code") or 3)
                for item in reg_map:
                    if not isinstance(item, dict):
                        continue
                    target_code = str(item.get("sensor_code") or item.get("name") or "").strip().lower()
                    sensor_obj = by_code.get(target_code)
                    if sensor_obj is not None:
                        sensor_obj.register_mapping_json = json.dumps(
                            {
                                "protocol": "MODBUS_TCP",
                                "unit_id": int(item.get("unit_id") or default_unit_id),
                                "function_code": int(item.get("function_code") or default_fc),
                                "register_address": int(item.get("address", 0)),
                                "register_offset": int(item.get("register_offset", 0)),
                                "register_count": int(item.get("count", 1)),
                                "data_type": item.get("data_type", "uint16"),
                                "word_order": item.get("word_order", "big"),
                                "byte_order": item.get("byte_order", "big"),
                                "scale": float(item.get("scale", 1.0)),
                                "offset": float(item.get("offset", 0.0)),
                                "polling_interval_sec": item.get("polling_interval_sec"),
                            }
                        )

        db.commit()
        db.refresh(row)
        return cls.get_protocol_config(db, device_id)

    @classmethod
    def validate_protocol_config(
        cls,
        db: Session,
        device_id: str,
    ) -> ProtocolValidationResponse:
        device = cls._get_device_or_404(db, device_id)
        row = db.execute(
            select(DeviceProtocolConfig).where(DeviceProtocolConfig.device_id == device_id)
        ).scalar_one_or_none()

        now = _utc_now_naive()
        if row is None:
            adapter_status = get_protocol_adapter_status(device.connectivity_protocol or "MQTT")
            return ProtocolValidationResponse(
                device_id=device_id,
                protocol=(device.connectivity_protocol or "MQTT").upper(),
                valid=False,
                adapter_operational=adapter_status.runtime_operational,
                validation_status="NOT_CONFIGURED",
                message="No saved protocol configuration found for this device.",
                validated_at=now,
            )

        schema_cls = PROTOCOL_SCHEMA_MAP.get(row.protocol)
        adapter_status = get_protocol_adapter_status(row.protocol)

        try:
            raw_cfg = json.loads(row.config_json) if row.config_json else {}
            if not schema_cls:
                raise ValueError(f"No validation schema for protocol {row.protocol}")
            schema_cls.model_validate(raw_cfg)
            feature_ok, feature_msg = cls._validate_runtime_feature_support(row.protocol, raw_cfg)
            if not feature_ok:
                valid = False
                v_status = "UNSUPPORTED_OPTION"
                msg = feature_msg or adapter_status.message
            else:
                valid = True
                v_status = (
                    "OPERATIONAL"
                    if adapter_status.runtime_operational
                    else "ADAPTER_NOT_OPERATIONAL"
                )
                msg = adapter_status.message
        except Exception as exc:
            valid = False
            v_status = "INVALID_CONFIG"
            msg = str(exc)

        row.last_validated_at = now
        row.last_validation_status = v_status
        row.last_validation_message = msg
        db.commit()

        return ProtocolValidationResponse(
            device_id=device_id,
            protocol=row.protocol,
            valid=valid,
            adapter_operational=adapter_status.runtime_operational,
            validation_status=v_status,
            message=msg,
            validated_at=now,
        )

    @classmethod
    def get_protocol_runtime(
        cls,
        db: Session,
        device_id: str,
    ) -> DeviceProtocolRuntimeResponse:
        device = cls._get_device_or_404(db, device_id)
        cfg = cls.get_protocol_config(db, device_id)
        proto = (cfg.protocol or device.connectivity_protocol or "MQTT").upper()
        adapter_status = get_protocol_adapter_status(proto)
        metrics = TelemetryIngestService.get_device_runtime_metrics(device.id)

        active_ws_sessions = 0
        try:
            r = get_redis_client()
            active_ws_sessions = int(r.hlen(f"localiot:device:{device.id}:ws_sessions") or 0)
        except Exception:
            active_ws_sessions = 0

        now_utc = datetime.now(timezone.utc)

        def _parse_iso(val: str | None) -> datetime | None:
            if not val:
                return None
            try:
                dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
                return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
            except ValueError:
                return None

        last_msg_dt = _parse_iso(metrics.get("last_message_at"))
        last_hb_dt = _parse_iso(metrics.get("last_heartbeat_at"))
        dev_seen = device.last_seen
        if dev_seen is not None:
            dev_seen = dev_seen.replace(tzinfo=timezone.utc) if dev_seen.tzinfo is None else dev_seen.astimezone(timezone.utc)

        latest_activity = max(
            [d for d in (last_msg_dt, last_hb_dt, dev_seen) if d is not None],
            default=None,
        )

        auth_fail = get_gateway_auth_failure(device.gateway_id, proto)
        auth_fail_dt = _parse_iso(auth_fail.get("timestamp")) if auth_fail else None
        if auth_fail and auth_fail.get("device_id") not in (None, device.id):
            auth_fail_dt = None

        gateway = db.get(Gateway, device.gateway_id)
        uplink_proto = (
            device.gateway_transport_protocol
            or (cfg.config.get("uplink_protocol") if isinstance(cfg.config, dict) else None)
            or (gateway.protocol if gateway and (gateway.protocol or "").upper() in {"MQTT", "HTTP", "COAP", "WEBSOCKET"} else None)
            or (proto if proto in {"MQTT", "HTTP", "COAP", "WEBSOCKET"} else "MQTT")
        ).upper()
        is_gateway_managed_bus = proto in {"MODBUS_TCP", "MODBUS_RTU", "OPC_UA"} or (
            device.management_method or ""
        ).upper() == "GATEWAY_MANAGED"

        nb_auth_fail = get_gateway_auth_failure(device.gateway_id, uplink_proto)
        nb_auth_fail_dt = _parse_iso(nb_auth_fail.get("timestamp")) if nb_auth_fail else None
        gw_act = get_gateway_activity(device.gateway_id, uplink_proto)
        gw_act_dt = _parse_iso(gw_act.get("timestamp")) if gw_act else None
        gw_db_dt = None
        if gateway and gateway.last_seen is not None:
            gw_db_dt = (
                gateway.last_seen.replace(tzinfo=timezone.utc)
                if gateway.last_seen.tzinfo is None
                else gateway.last_seen.astimezone(timezone.utc)
            )
        nb_latest = max([d for d in (gw_act_dt, gw_db_dt, last_msg_dt, last_hb_dt) if d is not None], default=None)

        if not device.is_active or (device.status or "").upper() not in ACTIVE_ADMIN_STATUSES:
            northbound_state = "DISABLED"
        elif gateway is None or not gateway.is_active or (gateway.status or "").upper() not in ACTIVE_ADMIN_STATUSES:
            northbound_state = "DISABLED"
        elif nb_auth_fail_dt is not None and (nb_latest is None or nb_auth_fail_dt > nb_latest) and active_ws_sessions == 0:
            northbound_state = "AUTH_FAILED"
        elif uplink_proto == "WEBSOCKET" and active_ws_sessions > 0:
            northbound_state = "ONLINE"
        elif nb_latest is not None:
            northbound_state = (
                "ONLINE" if (now_utc - nb_latest).total_seconds() <= DEFAULT_HEARTBEAT_WINDOW_SECONDS else "OFFLINE"
            )
        else:
            northbound_state = "AWAITING_HEARTBEAT"

        sb_details = TelemetryIngestService.get_southbound_status(device.id)
        sb_raw_state = (sb_details.get("state") or "").upper()
        sb_success_dt = _parse_iso(sb_details.get("last_success_at"))
        sb_fail_dt = _parse_iso(sb_details.get("last_failure_at"))

        if not device.is_active or (device.status or "").upper() not in ACTIVE_ADMIN_STATUSES:
            southbound_state = "DISABLED"
        elif is_gateway_managed_bus:
            if proto == "MODBUS_TCP" and not (cfg.config.get("host") or device.ip_address):
                southbound_state = "NOT_CONFIGURED"
            elif sb_raw_state == "ONLINE" and sb_success_dt is not None:
                if (now_utc - sb_success_dt).total_seconds() <= DEFAULT_HEARTBEAT_WINDOW_SECONDS:
                    southbound_state = "ONLINE"
                else:
                    southbound_state = "OFFLINE"
            elif sb_raw_state in {"OFFLINE", "ERROR", "TIMEOUT", "DEGRADED"}:
                southbound_state = sb_raw_state
            elif sb_fail_dt is not None and (sb_success_dt is None or sb_fail_dt >= sb_success_dt):
                southbound_state = "ERROR"
            else:
                southbound_state = "AWAITING_READ"
        else:
            southbound_state = northbound_state

        if is_gateway_managed_bus:
            if not device.is_active or (device.status or "").upper() not in ACTIVE_ADMIN_STATUSES:
                connection_state = "DISABLED"
            elif northbound_state == "AUTH_FAILED":
                connection_state = "AUTH_FAILED"
            elif northbound_state == "OFFLINE":
                connection_state = "GATEWAY_OFFLINE"
            elif southbound_state in {"OFFLINE", "ERROR", "TIMEOUT"}:
                connection_state = "SOUTHBOUND_OFFLINE"
            elif northbound_state == "ONLINE" and southbound_state == "ONLINE":
                connection_state = "ONLINE"
            elif southbound_state == "NOT_CONFIGURED":
                connection_state = "NOT_CONFIGURED"
            else:
                connection_state = "AWAITING_HEARTBEAT"
            integration_verified = bool(
                northbound_state == "ONLINE"
                and southbound_state == "ONLINE"
                and metrics["messages_received"] > 0
            )
        else:
            if not adapter_status.runtime_operational:
                connection_state = "NOT_SUPPORTED"
            elif not device.is_active or (device.status or "").upper() not in ACTIVE_ADMIN_STATUSES:
                connection_state = "DISABLED"
            elif auth_fail_dt is not None and (latest_activity is None or auth_fail_dt > latest_activity) and active_ws_sessions == 0:
                connection_state = "AUTH_FAILED"
            elif proto == "WEBSOCKET" and active_ws_sessions > 0:
                connection_state = "ONLINE"
            elif latest_activity is not None:
                age_sec = (now_utc - latest_activity).total_seconds()
                connection_state = "ONLINE" if age_sec <= DEFAULT_HEARTBEAT_WINDOW_SECONDS else "OFFLINE"
            else:
                dev_act = get_gateway_activity(device.gateway_id, proto, scope="device")
                dev_act_dt = _parse_iso(dev_act.get("timestamp")) if dev_act and dev_act.get("device_id") == device.id else None
                if dev_act_dt is not None:
                    age_sec = (now_utc - dev_act_dt).total_seconds()
                    connection_state = "ONLINE" if age_sec <= DEFAULT_HEARTBEAT_WINDOW_SECONDS else "OFFLINE"
                else:
                    connection_state = "AWAITING_HEARTBEAT"
            integration_verified = bool(adapter_status.runtime_operational and connection_state == "ONLINE")

        return DeviceProtocolRuntimeResponse(
            device_id=device.id,
            protocol=proto,
            gateway_transport_protocol=uplink_proto if is_gateway_managed_bus else device.gateway_transport_protocol,
            connection_state=connection_state,
            northbound_state=northbound_state,
            southbound_state=southbound_state,
            southbound_details=sb_details,
            integration_verified=integration_verified,
            adapter_status=adapter_status,
            active_ws_sessions=active_ws_sessions,
            message_count=metrics["messages_received"],
            messages_by_protocol=metrics["messages_by_protocol"],
            duplicate_count=metrics["duplicate_count"],
            error_count=metrics["error_count"],
            last_error=metrics["last_error"],
            last_error_at=metrics["last_error_at"],
            last_error_protocol=metrics["last_error_protocol"],
            last_message_at=metrics["last_message_at"],
            last_heartbeat_at=metrics["last_heartbeat_at"],
            last_protocol=metrics["last_protocol"],
            offline_queue_depth=metrics["edge_offline_queue_depth"],
            edge_retransmissions=metrics["edge_retransmissions"],
            edge_error_count=metrics["edge_error_count"],
            edge_adapter_state=metrics["edge_adapter_state"],
            edge_reported_at=metrics["edge_reported_at"],
            unsupported_features=cls._unsupported_features_for_protocol(proto),
        )

    @classmethod
    def get_industrial_profile(cls, db: Session, device_id: str) -> dict[str, Any]:
        """
        Return the authoritative Modbus TCP equipment config, gateway uplink protocol,
        and merged per-sensor register mappings for gateway-managed industrial devices.
        """
        device = cls._get_device_or_404(db, device_id)
        gateway = db.get(Gateway, device.gateway_id)
        cfg_resp = cls.get_protocol_config(db, device_id)
        cfg = dict(cfg_resp.config or {})

        sensors = db.execute(
            select(Sensor).where(Sensor.device_id == device.id, Sensor.is_active == True)  # noqa: E712
        ).scalars().all()

        reg_map_by_code: dict[str, dict[str, Any]] = {}
        for item in cfg.get("register_map") or []:
            if isinstance(item, dict):
                code_key = str(item.get("sensor_code") or item.get("name") or "").strip().lower()
                if code_key:
                    reg_map_by_code[code_key] = item

        default_unit_id = int(cfg.get("unit_id") or 1)
        default_fc = int(cfg.get("function_code") or 3)
        default_poll = int(cfg.get("polling_interval_sec") or 10)

        sensor_mappings: list[dict[str, Any]] = []
        for s in sensors:
            rm = s.register_mapping or {}
            cfg_item = reg_map_by_code.get(s.code.strip().lower(), {})
            reg_addr = rm.get("register_address") if "register_address" in rm else cfg_item.get("address")
            if reg_addr is None:
                continue
            sensor_mappings.append(
                {
                    "sensor_id": s.id,
                    "sensor_code": s.code,
                    "sensor_name": s.name,
                    "sensor_type": s.sensor_type,
                    "unit": s.unit,
                    "data_type": rm.get("data_type") or cfg_item.get("data_type") or "uint16",
                    "unit_id": int(rm.get("unit_id") or cfg_item.get("unit_id") or default_unit_id),
                    "function_code": int(rm.get("function_code") or cfg_item.get("function_code") or default_fc),
                    "register_address": int(reg_addr),
                    "register_offset": int(rm.get("register_offset") if "register_offset" in rm else cfg_item.get("register_offset", 0)),
                    "register_count": int(rm.get("register_count") or cfg_item.get("count") or 1),
                    "word_order": rm.get("word_order") or cfg_item.get("word_order") or "big",
                    "byte_order": rm.get("byte_order") or cfg_item.get("byte_order") or "big",
                    "scale": float(rm.get("scale") if "scale" in rm else cfg_item.get("scale", 1.0)),
                    "offset": float(rm.get("offset") if "offset" in rm else cfg_item.get("offset", 0.0)),
                    "polling_interval_sec": int(
                        rm.get("polling_interval_sec")
                        or cfg_item.get("polling_interval_sec")
                        or s.sampling_interval
                        or default_poll
                    ),
                }
            )

        uplink = (
            device.gateway_transport_protocol
            or cfg.get("uplink_protocol")
            or (gateway.protocol if gateway else None)
            or "MQTT"
        ).upper()

        return {
            "device_id": device.id,
            "device_code": device.code,
            "device_name": device.name,
            "gateway_id": device.gateway_id,
            "gateway_code": gateway.code if gateway else None,
            "device_category": device.device_category,
            "management_method": device.management_method,
            "equipment_protocol": cfg_resp.protocol,
            "communication_mode": cfg_resp.communication_mode,
            "gateway_uplink_protocol": uplink,
            "mqtt_telemetry_topic": f"localiot/v1/devices/{device.id}/telemetry",
            "mqtt_status_topic": f"localiot/v1/devices/{device.id}/status",
            "modbus_tcp": {
                "host": cfg.get("host") or device.ip_address,
                "port": int(cfg.get("port") or 502),
                "unit_id": default_unit_id,
                "function_code": default_fc,
                "polling_interval_sec": default_poll,
                "timeout_ms": int(cfg.get("timeout_ms") or 2000),
                "retries": int(cfg.get("retries") or 2),
            },
            "sensor_mappings": sensor_mappings,
        }

    @classmethod
    def verify_southbound_modbus_tcp(cls, db: Session, device_id: str) -> dict[str, Any]:
        """
        Actively probe the configured Modbus TCP endpoint on authorized lab networks
        without writing any measurement to InfluxDB or mutating sensor.last_reading_at.
        """
        device = cls._get_device_or_404(db, device_id)
        profile = cls.get_industrial_profile(db, device_id)
        mb = profile["modbus_tcp"]
        raw_host = mb.get("host")
        port = int(mb.get("port") or 502)
        unit_id = int(mb.get("unit_id") or 1)
        function_code = int(mb.get("function_code") or 3)
        reg_address = 0
        reg_count = 1
        if profile["sensor_mappings"]:
            first = profile["sensor_mappings"][0]
            unit_id = int(first["unit_id"])
            function_code = int(first["function_code"])
            reg_address = int(first["register_address"]) + int(first["register_offset"])
            reg_count = int(first["register_count"])

        if not raw_host:
            return {
                "device_id": device.id,
                "connected": False,
                "southbound_state": "NOT_CONFIGURED",
                "message": "Modbus TCP host is not configured.",
            }

        try:
            target_ip = _validate_target_host(str(raw_host))
        except ValueError as exc:
            TelemetryIngestService.record_southbound_status(
                db,
                device,
                southbound_protocol="MODBUS_TCP",
                state="ERROR",
                read_ok=False,
                host=str(raw_host),
                port=port,
                unit_id=unit_id,
                error=str(exc),
                advance_northbound=False,
            )
            return {
                "device_id": device.id,
                "connected": False,
                "southbound_state": "INVALID_INPUT",
                "message": str(exc),
            }

        timeout_sec = max(0.3, min(float(mb.get("timeout_ms") or 2000) / 1000.0, 5.0))
        try:
            registers, latency_ms = _read_modbus_tcp_registers(
                target_ip,
                port,
                unit_id=unit_id,
                function_code=function_code,
                register_address=reg_address,
                register_count=reg_count,
                timeout=timeout_sec,
            )
            TelemetryIngestService.record_southbound_status(
                db,
                device,
                southbound_protocol="MODBUS_TCP",
                state="ONLINE",
                read_ok=True,
                host=target_ip,
                port=port,
                unit_id=unit_id,
                latency_ms=latency_ms,
                advance_northbound=False,
            )
            return {
                "device_id": device.id,
                "connected": True,
                "southbound_state": "ONLINE",
                "host": target_ip,
                "port": port,
                "unit_id": unit_id,
                "function_code": function_code,
                "register_address": reg_address,
                "registers": registers,
                "latency_ms": latency_ms,
                "message": f"Modbus TCP read succeeded at {target_ip}:{port} (unit {unit_id}, addr {reg_address}).",
            }
        except Exception as exc:
            TelemetryIngestService.record_southbound_status(
                db,
                device,
                southbound_protocol="MODBUS_TCP",
                state="OFFLINE",
                read_ok=False,
                host=target_ip,
                port=port,
                unit_id=unit_id,
                error=str(exc),
                advance_northbound=False,
            )
            return {
                "device_id": device.id,
                "connected": False,
                "southbound_state": "OFFLINE",
                "host": target_ip,
                "port": port,
                "unit_id": unit_id,
                "message": f"Modbus TCP read failed at {target_ip}:{port}: {exc}",
            }
