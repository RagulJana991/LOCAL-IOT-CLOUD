"""
app/modules/device_templates/validators/protocol.py

Reusable industrial protocol, capability, and Modbus register mapping validators
for Phase 5A.3.2-C device templates.

Reuses `ModbusRegisterMapping` and `REGISTER_COUNT_BY_TYPE` from
`app.modules.sensors.schemas.sensor` without requiring live equipment connectivity
and while keeping deployment-specific addresses/hosts/credentials separate.
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Literal, Optional, Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.modules.device_templates.constants import (
    VALID_CONNECTIVITY_PROTOCOLS,
    VALID_GATEWAY_TRANSPORTS,
)
from app.modules.device_templates.validators.security import (
    assert_no_forbidden_template_data,
    assert_safe_string_value,
)
from app.modules.sensors.schemas.sensor import (
    ModbusRegisterMapping,
    REGISTER_COUNT_BY_TYPE,
)

_CAPABILITY_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9._:-]{0,59}$")

_INDUSTRIAL_PROTOCOLS: frozenset[str] = frozenset({"MODBUS_TCP", "MODBUS_RTU", "OPC_UA"})
_MODBUS_PROTOCOLS: frozenset[str] = frozenset({"MODBUS_TCP", "MODBUS_RTU"})


# ---------------------------------------------------------------------------
# Strict reusable protocol configuration schemas (NO host/IP/credentials/unit_id)
# ---------------------------------------------------------------------------

class _BaseTemplateProtocolConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TemplateModbusTcpConfig(_BaseTemplateProtocolConfig):
    port: int = Field(502, ge=1, le=65535)
    function_code: Literal[1, 2, 3, 4] = 3
    polling_interval_sec: int = Field(5, ge=1, le=86400)
    timeout_ms: int = Field(2000, ge=200, le=30000)
    retries: int = Field(2, ge=0, le=10)
    word_order: Literal["big", "little"] = "big"
    byte_order: Literal["big", "little"] = "big"
    register_base: Literal[0, 1] = 0
    zero_based_addressing: bool = True
    uplink_protocol: Optional[Literal["MQTT", "HTTP", "COAP", "WEBSOCKET"]] = None


class TemplateModbusRtuConfig(_BaseTemplateProtocolConfig):
    baud_rate: Literal[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200] = 9600
    parity: Literal["N", "E", "O"] = "N"
    stop_bits: Literal[1, 2] = 1
    data_bits: Literal[7, 8] = 8
    function_code: Literal[1, 2, 3, 4] = 3
    polling_interval_sec: int = Field(5, ge=1, le=86400)
    timeout_ms: int = Field(2000, ge=200, le=30000)
    retries: int = Field(2, ge=0, le=10)
    word_order: Literal["big", "little"] = "big"
    byte_order: Literal["big", "little"] = "big"
    uplink_protocol: Optional[Literal["MQTT", "HTTP", "COAP", "WEBSOCKET"]] = None


class TemplateOpcUaConfig(_BaseTemplateProtocolConfig):
    security_policy: Literal["None", "Basic256Sha256", "Aes128_Sha256_RsaOaep"] = "Basic256Sha256"
    security_mode: Literal["None", "Sign", "SignAndEncrypt"] = "SignAndEncrypt"
    auth_type: Literal["anonymous", "username_ref", "certificate_ref"] = "certificate_ref"
    polling_interval_sec: int = Field(5, ge=1, le=86400)
    timeout_ms: int = Field(5000, ge=200, le=60000)
    uplink_protocol: Optional[Literal["MQTT", "HTTP", "COAP", "WEBSOCKET"]] = None


class TemplateMqttConfig(_BaseTemplateProtocolConfig):
    broker_port: int = Field(8883, ge=1, le=65535)
    use_tls: bool = True
    qos: Literal[0, 1, 2] = 1
    keepalive_seconds: int = Field(60, ge=5, le=3600)
    telemetry_topic_template: Optional[str] = Field(None, min_length=1, max_length=255)
    status_topic_template: Optional[str] = Field(None, min_length=1, max_length=255)
    command_topic_template: Optional[str] = Field(None, min_length=1, max_length=255)


class TemplateHttpConfig(_BaseTemplateProtocolConfig):
    request_path_template: str = Field(
        "/api/v1/devices/{device_id}/telemetry",
        min_length=1,
        max_length=255,
    )
    auth_method: Literal["api_key_header", "bearer_ref", "basic_ref", "mtls"] = "api_key_header"
    use_tls: bool = True
    verify_tls: bool = True
    reporting_interval_sec: int = Field(10, ge=1, le=86400)
    timeout_sec: int = Field(10, ge=1, le=120)
    retry_max_attempts: int = Field(3, ge=0, le=20)
    heartbeat_interval_sec: int = Field(30, ge=5, le=3600)


class TemplateCoapConfig(_BaseTemplateProtocolConfig):
    udp_port: int = Field(5683, ge=1, le=65535)
    resource_uri: str = Field("/telemetry", min_length=1, max_length=255)
    security_mode: Literal["session_hmac", "session_aead", "psk_ref", "dtls_cert"] = "session_hmac"
    message_type: Literal["CON", "NON"] = "CON"
    ack_timeout_sec: float = Field(2.0, ge=0.5, le=30.0)
    max_retransmits: int = Field(4, ge=0, le=10)
    reporting_interval_sec: int = Field(10, ge=1, le=86400)
    heartbeat_interval_sec: int = Field(30, ge=5, le=3600)


class TemplateWebSocketConfig(_BaseTemplateProtocolConfig):
    direction: Literal["bidirectional", "inbound"] = "inbound"
    auth_method: Literal["ticket", "api_key_header"] = "ticket"
    reconnect_interval_sec: int = Field(5, ge=1, le=3600)
    verify_tls: bool = True
    heartbeat_interval_sec: int = Field(30, ge=5, le=3600)
    ack_timeout_sec: int = Field(5, ge=1, le=60)


# Extensible registry — future supported protocols register their schema here.
TEMPLATE_PROTOCOL_CONFIG_SCHEMAS: dict[str, type[BaseModel]] = {
    "MODBUS_TCP": TemplateModbusTcpConfig,
    "MODBUS_RTU": TemplateModbusRtuConfig,
    "OPC_UA": TemplateOpcUaConfig,
    "MQTT": TemplateMqttConfig,
    "HTTP": TemplateHttpConfig,
    "COAP": TemplateCoapConfig,
    "WEBSOCKET": TemplateWebSocketConfig,
}


class TemplateCapabilityObject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., min_length=1, max_length=60)
    display_name: Optional[str] = Field(None, min_length=1, max_length=120)
    category: Optional[str] = Field(None, min_length=1, max_length=50)
    required: bool = True

    @field_validator("key")
    @classmethod
    def normalize_key(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not _CAPABILITY_ID_RE.match(cleaned):
            raise ValueError(f"Invalid capability identifier '{value}'.")
        return cleaned


def _format_pydantic_error(exc: ValidationError) -> str:
    messages: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err.get("loc", ()))
        msg = err.get("msg", "Invalid value")
        messages.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(messages)


def validate_template_protocol_config(
    connectivity_protocol: str,
    gateway_transport_protocol: str | None,
    protocol_config: dict[str, Any] | None,
) -> dict[str, Any] | None:
    proto = (connectivity_protocol or "").strip().upper()
    if proto not in VALID_CONNECTIVITY_PROTOCOLS:
        raise ValueError(f"Unsupported connectivity protocol '{connectivity_protocol}'.")

    if gateway_transport_protocol is not None:
        gtp = gateway_transport_protocol.strip().upper()
        if gtp not in VALID_GATEWAY_TRANSPORTS:
            raise ValueError(
                f"Unsupported gateway_transport_protocol '{gateway_transport_protocol}'."
            )
    else:
        gtp = None

    if protocol_config is None:
        return None
    if not isinstance(protocol_config, dict):
        raise ValueError("protocol_config must be a JSON object.")

    # Security boundary check BEFORE schema validation so secret keys get clear errors.
    assert_no_forbidden_template_data(protocol_config, path="protocol_config", check_uuid_values=True)

    schema_cls = TEMPLATE_PROTOCOL_CONFIG_SCHEMAS.get(proto)
    if schema_cls is None:
        raise ValueError(f"No template configuration schema registered for protocol '{proto}'.")

    try:
        validated = schema_cls.model_validate(protocol_config)
    except ValidationError as exc:
        raise ValueError(
            f"Invalid protocol_config for {proto}: {_format_pydantic_error(exc)}"
        ) from exc

    dumped = validated.model_dump(exclude_none=True)

    # Ensure uplink consistency when both fields are specified.
    uplink = dumped.get("uplink_protocol")
    if uplink is not None and gtp is not None and uplink != gtp:
        raise ValueError(
            f"protocol_config.uplink_protocol ('{uplink}') must match gateway_transport_protocol ('{gtp}')."
        )

    return dumped


def validate_capabilities(capabilities: list[Any] | None) -> list[Any]:
    if capabilities is None:
        return []
    if not isinstance(capabilities, list):
        raise ValueError("capabilities must be a list.")
    if len(capabilities) > 50:
        raise ValueError("capabilities cannot contain more than 50 entries.")

    normalized: list[Any] = []
    seen_keys: set[str] = set()

    for idx, item in enumerate(capabilities):
        if isinstance(item, str):
            key = item.strip().upper()
            assert_safe_string_value(key, field_path=f"capabilities[{idx}]")
            if not _CAPABILITY_ID_RE.match(key):
                raise ValueError(f"Invalid capability identifier at capabilities[{idx}].")
            if key not in seen_keys:
                seen_keys.add(key)
                normalized.append(key)
        elif isinstance(item, dict):
            assert_no_forbidden_template_data(item, path=f"capabilities[{idx}]", check_uuid_values=True)
            try:
                obj = TemplateCapabilityObject.model_validate(item)
            except ValidationError as exc:
                raise ValueError(
                    f"Invalid capability object at capabilities[{idx}]: {_format_pydantic_error(exc)}"
                ) from exc
            if obj.key not in seen_keys:
                seen_keys.add(obj.key)
                normalized.append(obj.model_dump(exclude_none=True))
        else:
            raise ValueError(f"capabilities[{idx}] must be a string or capability object.")

    return normalized


def validate_modbus_register_mapping(
    raw_mapping: dict[str, Any] | ModbusRegisterMapping | None,
    *,
    version_protocol: str,
) -> dict[str, Any] | None:
    """
    Validate a sensor's Modbus register mapping reusing `ModbusRegisterMapping`.

    Enforces strict data-type/register-count/function-code compatibility rather
    than silently resizing invalid register counts.
    """
    if raw_mapping is None:
        return None

    ver_proto = (version_protocol or "").strip().upper()
    if ver_proto not in _INDUSTRIAL_PROTOCOLS:
        raise ValueError(
            f"register_mapping is only allowed for industrial protocols ({', '.join(sorted(_INDUSTRIAL_PROTOCOLS))}), not '{ver_proto}'."
        )

    if isinstance(raw_mapping, ModbusRegisterMapping):
        raw_dict = raw_mapping.model_dump()
    elif isinstance(raw_mapping, dict):
        # Reject forbidden secret/host/IP keys inside nested mapping JSON.
        assert_no_forbidden_template_data(raw_mapping, path="register_mapping", check_uuid_values=True)
        allowed_keys = set(ModbusRegisterMapping.model_fields.keys())
        unexpected = set(raw_mapping.keys()) - allowed_keys
        if unexpected:
            raise ValueError(
                f"Unexpected field(s) in register_mapping: {', '.join(sorted(unexpected))}."
            )
        raw_dict = dict(raw_mapping)
    else:
        raise ValueError("register_mapping must be a JSON object.")

    mapping_proto = str(raw_dict.get("protocol") or ver_proto).strip().upper()
    if mapping_proto != ver_proto:
        raise ValueError(
            f"register_mapping.protocol ('{mapping_proto}') must match version connectivity_protocol ('{ver_proto}')."
        )
    raw_dict["protocol"] = mapping_proto

    # Strict pre-check BEFORE ModbusRegisterMapping auto-bumps register_count.
    data_type = str(raw_dict.get("data_type", "uint16"))
    expected_count = REGISTER_COUNT_BY_TYPE.get(data_type)
    if expected_count is None:
        raise ValueError(f"Unsupported Modbus data_type '{data_type}'.")

    explicit_count = raw_dict.get("register_count")
    if explicit_count is not None:
        if not isinstance(explicit_count, int) or isinstance(explicit_count, bool):
            raise ValueError("register_mapping.register_count must be an integer.")
        if explicit_count < expected_count:
            raise ValueError(
                f"register_count ({explicit_count}) is incompatible with data_type '{data_type}' "
                f"(requires at least {expected_count} register(s))."
            )
        if explicit_count != expected_count:
            raise ValueError(
                f"register_count ({explicit_count}) does not match data_type '{data_type}' "
                f"(expected {expected_count} register(s))."
            )
    else:
        raw_dict["register_count"] = expected_count

    try:
        validated = ModbusRegisterMapping.model_validate(raw_dict)
    except ValidationError as exc:
        raise ValueError(f"Invalid register_mapping: {_format_pydantic_error(exc)}") from exc

    if validated.scale == 0.0:
        raise ValueError("register_mapping.scale must not be zero.")
    if not math.isfinite(validated.scale) or not math.isfinite(validated.offset):
        raise ValueError("register_mapping.scale and offset must be finite numbers.")

    # Function code compatibility checks for Modbus protocols.
    if ver_proto in _MODBUS_PROTOCOLS:
        if validated.function_code in (1, 2) and validated.data_type != "bool":
            raise ValueError(
                f"Modbus function_code {validated.function_code} (bit register) is only compatible "
                f"with data_type 'bool', not '{validated.data_type}'."
            )
        if validated.function_code in (3, 4) and validated.data_type == "bool":
            raise ValueError(
                f"Modbus function_code {validated.function_code} (16-bit register) is incompatible "
                f"with data_type 'bool'; use function_code 1 or 2 for coils/discrete inputs."
            )

    effective_end = (
        validated.register_address
        + validated.register_offset
        + validated.register_count
        - 1
    )
    if effective_end > 65535:
        raise ValueError("Effective Modbus register range exceeds 65535.")

    return validated.model_dump()


def validate_register_overlaps(
    sensor_entries: Sequence[tuple[str, dict[str, Any] | None]],
) -> None:
    """
    Validate that no two sensors within a template version define overlapping
    Modbus register ranges for the same (unit_id, function_code).

    `sensor_entries` is a sequence of `(sensor_code, register_mapping_dict_or_None)`.
    """
    # Map (unit_id, function_code) -> list of (start, end, sensor_code)
    ranges_by_bank: dict[tuple[int, int], list[tuple[int, int, str]]] = {}

    for code, mapping in sensor_entries:
        if not mapping:
            continue
        proto = str(mapping.get("protocol", "")).upper()
        if proto not in _MODBUS_PROTOCOLS:
            continue
        unit_id = int(mapping.get("unit_id", 1))
        fc = int(mapping.get("function_code", 3))
        start = int(mapping["register_address"]) + int(mapping.get("register_offset", 0))
        count = int(mapping.get("register_count", 1))
        end = start + count - 1
        ranges_by_bank.setdefault((unit_id, fc), []).append((start, end, code))

    for (unit_id, fc), spans in ranges_by_bank.items():
        spans.sort(key=lambda item: (item[0], item[1], item[2]))
        for idx in range(1, len(spans)):
            prev_start, prev_end, prev_code = spans[idx - 1]
            curr_start, curr_end, curr_code = spans[idx]
            if curr_start <= prev_end:
                raise ValueError(
                    f"Incompatible Modbus register overlap detected on unit_id={unit_id}, "
                    f"function_code={fc}: sensor '{prev_code}' ({prev_start}..{prev_end}) "
                    f"overlaps sensor '{curr_code}' ({curr_start}..{curr_end})."
                )


def validate_sensor_definition(
    *,
    data_type: str,
    min_value: float | None,
    max_value: float | None,
    default_value: str | None,
    sampling_interval: int | None,
    calibration_scale: float,
    calibration_offset: float,
    display_order: int,
    register_mapping: dict[str, Any] | ModbusRegisterMapping | None,
    version_protocol: str,
) -> dict[str, Any] | None:
    """Validate all constraints for a template sensor definition."""
    if not math.isfinite(calibration_scale) or calibration_scale == 0.0:
        raise ValueError("calibration_scale must be a finite non-zero number.")
    if not math.isfinite(calibration_offset):
        raise ValueError("calibration_offset must be a finite number.")
    if sampling_interval is not None and (sampling_interval < 1 or sampling_interval > 86400):
        raise ValueError("sampling_interval must be between 1 and 86400 seconds.")
    if display_order < 0:
        raise ValueError("display_order must be a non-negative integer.")

    if min_value is not None and not math.isfinite(min_value):
        raise ValueError("min_value must be a finite number.")
    if max_value is not None and not math.isfinite(max_value):
        raise ValueError("max_value must be a finite number.")
    if (min_value is not None or max_value is not None) and data_type != "number":
        raise ValueError("min_value and max_value are only valid when data_type is 'number'.")
    if min_value is not None and max_value is not None and min_value > max_value:
        raise ValueError("min_value must be less than or equal to max_value.")

    if default_value is not None:
        assert_safe_string_value(default_value, field_path="default_value")
        if data_type == "number":
            try:
                parsed = float(default_value)
            except ValueError as exc:
                raise ValueError("default_value must be a valid number for data_type 'number'.") from exc
            if not math.isfinite(parsed):
                raise ValueError("default_value must be a finite number.")
            if min_value is not None and parsed < min_value:
                raise ValueError("default_value must be greater than or equal to min_value.")
            if max_value is not None and parsed > max_value:
                raise ValueError("default_value must be less than or equal to max_value.")
        elif data_type == "boolean":
            if default_value.strip().lower() not in {"true", "false", "1", "0"}:
                raise ValueError("default_value must be 'true', 'false', '1', or '0' for data_type 'boolean'.")
        elif data_type == "json":
            try:
                parsed_json = json.loads(default_value)
            except Exception as exc:
                raise ValueError("default_value must be valid JSON for data_type 'json'.") from exc
            assert_no_forbidden_template_data(parsed_json, path="default_value", check_uuid_values=True)
        elif data_type == "geo":
            raw = default_value.strip()
            try:
                geo_obj = json.loads(raw)
                if not isinstance(geo_obj, dict):
                    raise ValueError
                lat = geo_obj.get("lat", geo_obj.get("latitude"))
                lon = geo_obj.get("lon", geo_obj.get("lng", geo_obj.get("longitude")))
                if lat is None or lon is None:
                    raise ValueError
                lat_f, lon_f = float(lat), float(lon)
            except Exception:
                parts = [p.strip() for p in raw.split(",")]
                if len(parts) != 2:
                    raise ValueError("default_value for data_type 'geo' must be 'lat,lon' or a JSON object with lat/lon.")
                try:
                    lat_f, lon_f = float(parts[0]), float(parts[1])
                except ValueError as exc:
                    raise ValueError("default_value for data_type 'geo' must contain valid numeric coordinates.") from exc
            if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
                raise ValueError("default_value geo coordinates are out of range.")

    return validate_modbus_register_mapping(register_mapping, version_protocol=version_protocol)
