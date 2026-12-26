"""
app/modules/devices/services/protocol_adapter_registry.py

Distinguishes configured/schema protocol support from implemented runtime adapters.
Never claims an unimplemented protocol adapter is operational.
"""

from __future__ import annotations

import importlib.util

from app.modules.devices.schemas.protocol_config import ProtocolAdapterStatusResponse


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def get_protocol_adapter_status(protocol: str) -> ProtocolAdapterStatusResponse:
    proto = (protocol or "").strip().upper()
    has_paho = _has_module("paho.mqtt")
    has_httpx = _has_module("httpx")
    has_aiocoap = _has_module("aiocoap")
    has_cryptography = _has_module("cryptography")
    has_dtls = _has_module("DTLSSocket")
    has_websockets = _has_module("websockets")
    has_paramiko = _has_module("paramiko")
    has_pymodbus = _has_module("pymodbus")
    has_pyserial = _has_module("serial")
    has_asyncua = _has_module("asyncua")

    if proto == "MQTT":
        return ProtocolAdapterStatusResponse(
            protocol="MQTT",
            schema_supported=True,
            adapter_implemented=True,
            runtime_operational=True,
            status="OPERATIONAL",
            direction="bidirectional",
            dependencies_present={"paho.mqtt": has_paho},
            message="MQTT broker ingestion, command worker, and TLS/credential authentication are operational.",
        )

    if proto == "HTTP":
        return ProtocolAdapterStatusResponse(
            protocol="HTTP",
            schema_supported=True,
            adapter_implemented=True,
            runtime_operational=True,
            status="OPERATIONAL",
            direction="push_or_poll",
            dependencies_present={"httpx": has_httpx, "fastapi": True},
            message="HTTPS device telemetry ingestion (/api/v1/devices/{device_id}/telemetry) with X-Device-Key auth and idempotency is operational.",
        )

    if proto == "COAP":
        coap_ready = has_aiocoap and has_cryptography
        return ProtocolAdapterStatusResponse(
            protocol="COAP",
            schema_supported=True,
            adapter_implemented=coap_ready,
            runtime_operational=coap_ready,
            status="OPERATIONAL" if coap_ready else "NOT_SUPPORTED",
            direction="push",
            dependencies_present={
                "aiocoap": has_aiocoap,
                "cryptography": has_cryptography,
                "dtls": has_dtls,
            },
            message=(
                "CoAP UDP ingestion (/telemetry, /heartbeat) with HTTPS-bootstrapped session HMAC/AEAD auth is operational."
                + (
                    " Native DTLS (DTLSSocket) is supported."
                    if has_dtls
                    else " Native DTLS (DTLSSocket) is unavailable and disabled; use session_hmac or session_aead."
                )
                if coap_ready
                else "CoAP runtime dependencies (aiocoap / cryptography) are missing."
            ),
        )

    if proto == "WEBSOCKET":
        return ProtocolAdapterStatusResponse(
            protocol="WEBSOCKET",
            schema_supported=True,
            adapter_implemented=True,
            runtime_operational=True,
            status="OPERATIONAL",
            direction="bidirectional",
            dependencies_present={"websockets": has_websockets, "asgi_websocket": True},
            message="Device-authenticated WebSocket telemetry ingestion (/api/v1/telemetry/ws/devices/{device_id}) and dashboard streams are operational.",
        )

    if proto == "SSH":
        return ProtocolAdapterStatusResponse(
            protocol="SSH",
            schema_supported=True,
            adapter_implemented=has_paramiko,
            runtime_operational=has_paramiko,
            status="OPERATIONAL" if has_paramiko else "NOT_SUPPORTED",
            direction="management",
            dependencies_present={"paramiko": has_paramiko},
            message=(
                "SSH remote provisioning adapter (paramiko) is operational for Linux edge devices."
                if has_paramiko
                else "Paramiko is not installed; SSH adapter is unavailable."
            ),
        )

    if proto == "MODBUS_TCP":
        return ProtocolAdapterStatusResponse(
            protocol="MODBUS_TCP",
            schema_supported=True,
            adapter_implemented=False,
            runtime_operational=False,
            status="CONFIG_ONLY",
            direction="polling",
            dependencies_present={"pymodbus": has_pymodbus},
            message=(
                "Modbus TCP schema is validated and stored, but automated device-level Modbus TCP polling is not yet operational in Phase 2."
            ),
        )

    if proto == "MODBUS_RTU":
        return ProtocolAdapterStatusResponse(
            protocol="MODBUS_RTU",
            schema_supported=True,
            adapter_implemented=False,
            runtime_operational=False,
            status="NOT_SUPPORTED",
            direction="polling",
            dependencies_present={"pymodbus": has_pymodbus, "pyserial": has_pyserial},
            message=(
                "Modbus RTU configuration schema is supported, but the serial runtime adapter (pyserial) is not implemented/operational."
            ),
        )

    if proto == "OPC_UA":
        return ProtocolAdapterStatusResponse(
            protocol="OPC_UA",
            schema_supported=True,
            adapter_implemented=False,
            runtime_operational=False,
            status="NOT_SUPPORTED",
            direction="polling",
            dependencies_present={"asyncua": has_asyncua},
            message=(
                "OPC UA configuration schema is supported, but the OPC UA session adapter (asyncua) is not implemented/operational."
            ),
        )

    return ProtocolAdapterStatusResponse(
        protocol=proto or "UNKNOWN",
        schema_supported=False,
        adapter_implemented=False,
        runtime_operational=False,
        status="NOT_SUPPORTED",
        direction="unknown",
        dependencies_present={},
        message=f"Unsupported protocol '{proto}'.",
    )


def list_all_protocol_adapters() -> list[ProtocolAdapterStatusResponse]:
    return [
        get_protocol_adapter_status(proto)
        for proto in (
            "MQTT",
            "HTTP",
            "COAP",
            "WEBSOCKET",
            "MODBUS_TCP",
            "MODBUS_RTU",
            "OPC_UA",
            "SSH",
        )
    ]
