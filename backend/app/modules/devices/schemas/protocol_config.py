"""
app/modules/devices/schemas/protocol_config.py

Typed, validated protocol configuration schemas for device connectivity.
Rejects plaintext secrets and strips any secret-like fields on serialization.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

FORBIDDEN_SECRET_KEYS = {
    "password",
    "secret",
    "private_key",
    "passphrase",
    "api_key",
    "raw_token",
    "access_token",
    "refresh_token",
    "ssh_password",
    "tls_private_key",
    "client_secret",
}

SUPPORTED_PROTOCOLS = Literal[
    "MQTT",
    "HTTP",
    "COAP",
    "WEBSOCKET",
    "MODBUS_TCP",
    "MODBUS_RTU",
    "OPC_UA",
    "SSH",
]


def _assert_no_plaintext_secrets(data: Any, path: str = "") -> None:
    if isinstance(data, dict):
        for key, value in data.items():
            lowered = str(key).strip().lower()
            full_key = f"{path}.{key}" if path else str(key)
            if lowered in FORBIDDEN_SECRET_KEYS or (
                any(tok in lowered for tok in ("password", "private_key", "secret"))
                and not lowered.endswith("_ref")
                and not lowered.endswith("_id")
                and not lowered.endswith("_alias")
            ):
                raise ValueError(
                    f"Plaintext secret field '{full_key}' is not allowed in protocol configuration; use 'credential_ref' instead."
                )
            _assert_no_plaintext_secrets(value, full_key)
    elif isinstance(data, list):
        for idx, item in enumerate(data):
            _assert_no_plaintext_secrets(item, f"{path}[{idx}]")


def sanitize_protocol_config_dict(data: Any) -> Any:
    """Strip any forbidden secret keys recursively before returning via API."""
    if isinstance(data, dict):
        cleaned: dict[str, Any] = {}
        for key, value in data.items():
            lowered = str(key).strip().lower()
            if lowered in FORBIDDEN_SECRET_KEYS or (
                any(tok in lowered for tok in ("password", "private_key", "secret"))
                and not lowered.endswith("_ref")
                and not lowered.endswith("_id")
                and not lowered.endswith("_alias")
            ):
                continue
            cleaned[key] = sanitize_protocol_config_dict(value)
        return cleaned
    if isinstance(data, list):
        return [sanitize_protocol_config_dict(item) for item in data]
    return data


class RegisterMappingItem(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    sensor_code: Optional[str] = Field(None, min_length=1, max_length=50)
    unit_id: Optional[int] = Field(None, ge=1, le=247)
    function_code: Optional[Literal[1, 2, 3, 4]] = None
    address: int = Field(..., ge=0, le=65535)
    register_offset: int = Field(0, ge=0, le=65535)
    count: int = Field(1, ge=1, le=125)
    data_type: Literal["uint16", "int16", "uint32", "int32", "float32", "bool"] = "uint16"
    word_order: Literal["big", "little"] = "big"
    byte_order: Literal["big", "little"] = "big"
    unit: Optional[str] = Field(None, max_length=20)
    scale: float = 1.0
    offset: float = 0.0
    polling_interval_sec: Optional[int] = Field(None, ge=1, le=86400)

    @model_validator(mode="after")
    def normalize_mapping(self) -> "RegisterMappingItem":
        if not self.sensor_code:
            self.sensor_code = self.name.strip()
        min_count = 2 if self.data_type in {"uint32", "int32", "float32"} else 1
        if self.count < min_count:
            self.count = min_count
        if self.address + self.register_offset + self.count - 1 > 65535:
            raise ValueError("Effective Modbus register range exceeds 65535.")
        return self


class MqttProtocolConfig(BaseModel):
    broker_host: str = Field(..., min_length=1, max_length=255)
    broker_port: int = Field(8883, ge=1, le=65535)
    use_tls: bool = True
    client_id: Optional[str] = Field(None, max_length=128)
    username: Optional[str] = Field(None, max_length=128)
    telemetry_topic: Optional[str] = Field(None, max_length=255)
    command_topic: Optional[str] = Field(None, max_length=255)
    qos: Literal[0, 1, 2] = 1
    keepalive_seconds: int = Field(60, ge=5, le=3600)


class HttpProtocolConfig(BaseModel):
    base_url: Optional[str] = Field(None, max_length=500)
    request_path: str = Field("/api/v1/devices/{device_id}/telemetry", min_length=1, max_length=255)
    auth_method: Literal["api_key_header", "bearer_ref", "basic_ref", "mtls", "none"] = "api_key_header"
    use_tls: bool = True
    verify_tls: bool = True
    reporting_interval_sec: int = Field(10, ge=1, le=86400)
    timeout_sec: int = Field(10, ge=1, le=120)
    retry_max_attempts: int = Field(3, ge=0, le=20)
    heartbeat_interval_sec: int = Field(30, ge=5, le=3600)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None or not value.strip():
            return None
        parsed = urlparse(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("HTTP base_url must be a valid http:// or https:// URL")
        return value.strip()


class CoapProtocolConfig(BaseModel):
    host: str = Field(..., min_length=1, max_length=255)
    udp_port: int = Field(5683, ge=1, le=65535)
    resource_uri: str = Field("/telemetry", min_length=1, max_length=255)
    security_mode: Literal["session_hmac", "session_aead", "psk_ref", "dtls_cert", "no_sec"] = "session_hmac"
    message_type: Literal["CON", "NON"] = "CON"
    session_bootstrap_path: str = Field("/api/v1/devices/{device_id}/coap-session", min_length=1, max_length=255)
    ack_timeout_sec: float = Field(2.0, ge=0.5, le=30.0)
    max_retransmits: int = Field(4, ge=0, le=10)
    reporting_interval_sec: int = Field(10, ge=1, le=86400)
    heartbeat_interval_sec: int = Field(30, ge=5, le=3600)


class WebSocketProtocolConfig(BaseModel):
    endpoint_url: str = Field(..., min_length=5, max_length=500)
    direction: Literal["bidirectional", "inbound", "outbound"] = "inbound"
    auth_method: Literal["ticket", "bearer_ref", "api_key_header", "none"] = "ticket"
    reconnect_interval_sec: int = Field(5, ge=1, le=3600)
    verify_tls: bool = True
    heartbeat_interval_sec: int = Field(30, ge=5, le=3600)
    ack_timeout_sec: int = Field(5, ge=1, le=60)

    @field_validator("endpoint_url")
    @classmethod
    def validate_ws_url(cls, value: str) -> str:
        parsed = urlparse(value.strip())
        if parsed.scheme not in {"ws", "wss"} or not parsed.netloc:
            raise ValueError("WebSocket endpoint_url must be a valid ws:// or wss:// URL")
        return value.strip()


class ModbusTcpProtocolConfig(BaseModel):
    host: str = Field(..., min_length=1, max_length=255)
    port: int = Field(502, ge=1, le=65535)
    unit_id: int = Field(1, ge=1, le=247)
    function_code: Literal[1, 2, 3, 4] = 3
    register_map: list[RegisterMappingItem] = Field(default_factory=list)
    polling_interval_sec: int = Field(10, ge=1, le=86400)
    timeout_ms: int = Field(2000, ge=200, le=30000)
    retries: int = Field(2, ge=0, le=10)
    uplink_protocol: Optional[Literal["MQTT", "HTTP", "COAP", "WEBSOCKET"]] = None


class ModbusRtuProtocolConfig(BaseModel):
    serial_port: str = Field(..., min_length=1, max_length=128)
    baud_rate: Literal[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200] = 9600
    parity: Literal["N", "E", "O"] = "N"
    stop_bits: Literal[1, 2] = 1
    slave_id: int = Field(1, ge=1, le=247)
    register_map: list[RegisterMappingItem] = Field(default_factory=list)
    polling_interval_sec: int = Field(10, ge=1, le=86400)


class OpcUaProtocolConfig(BaseModel):
    endpoint_url: str = Field(..., min_length=6, max_length=500)
    security_policy: Literal["None", "Basic256Sha256", "Aes128_Sha256_RsaOaep"] = "None"
    security_mode: Literal["None", "Sign", "SignAndEncrypt"] = "None"
    auth_type: Literal["anonymous", "username_ref", "certificate_ref"] = "anonymous"
    node_ids: list[str] = Field(default_factory=list)
    polling_interval_sec: int = Field(10, ge=1, le=86400)

    @field_validator("endpoint_url")
    @classmethod
    def validate_opcua_url(cls, value: str) -> str:
        if not value.strip().lower().startswith("opc.tcp://"):
            raise ValueError("OPC UA endpoint_url must start with opc.tcp://")
        return value.strip()


class SshProtocolConfig(BaseModel):
    host: str = Field(..., min_length=1, max_length=255)
    port: int = Field(22, ge=1, le=65535)
    username: str = Field(..., min_length=1, max_length=100)
    auth_method: Literal["key_ref", "password_ref"] = "key_ref"
    host_key_fingerprint: Optional[str] = Field(None, max_length=255)


PROTOCOL_SCHEMA_MAP: dict[str, type[BaseModel]] = {
    "MQTT": MqttProtocolConfig,
    "HTTP": HttpProtocolConfig,
    "COAP": CoapProtocolConfig,
    "WEBSOCKET": WebSocketProtocolConfig,
    "MODBUS_TCP": ModbusTcpProtocolConfig,
    "MODBUS_RTU": ModbusRtuProtocolConfig,
    "OPC_UA": OpcUaProtocolConfig,
    "SSH": SshProtocolConfig,
}


class DeviceProtocolConfigUpsertRequest(BaseModel):
    protocol: SUPPORTED_PROTOCOLS
    communication_mode: Literal["PUSH", "POLLING"] = "PUSH"
    credential_ref: Optional[str] = Field(
        None,
        max_length=255,
        description="Non-secret reference to DeviceCredential.key_id or external secret alias",
    )
    config: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def reject_plaintext_secrets(cls, raw: Any) -> Any:
        if isinstance(raw, dict):
            _assert_no_plaintext_secrets(raw)
        return raw

    @model_validator(mode="after")
    def validate_typed_config(self) -> "DeviceProtocolConfigUpsertRequest":
        schema_cls = PROTOCOL_SCHEMA_MAP[self.protocol]
        validated = schema_cls.model_validate(self.config)
        self.config = validated.model_dump()
        return self


class ProtocolAdapterStatusResponse(BaseModel):
    protocol: str
    schema_supported: bool
    adapter_implemented: bool
    runtime_operational: bool
    status: str  # OPERATIONAL | CONFIG_ONLY | NOT_SUPPORTED
    direction: str
    dependencies_present: dict[str, bool] = Field(default_factory=dict)
    message: str


class DeviceProtocolConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: str
    protocol: str
    communication_mode: str
    gateway_transport_protocol: Optional[str] = None
    credential_ref: Optional[str] = None
    config: dict[str, Any] = Field(default_factory=dict)
    adapter_status: ProtocolAdapterStatusResponse
    last_validated_at: Optional[datetime] = None
    last_validation_status: Optional[str] = None
    last_validation_message: Optional[str] = None
    updated_at: Optional[datetime] = None


class ProtocolValidationResponse(BaseModel):
    device_id: str
    protocol: str
    valid: bool
    adapter_operational: bool
    validation_status: str
    message: str
    validated_at: datetime


class DeviceProtocolRuntimeResponse(BaseModel):
    device_id: str
    protocol: str
    gateway_transport_protocol: Optional[str] = None
    connection_state: str
    northbound_state: Optional[str] = None
    southbound_state: Optional[str] = None
    southbound_details: dict[str, Any] = Field(default_factory=dict)
    integration_verified: bool = False
    adapter_status: ProtocolAdapterStatusResponse
    active_ws_sessions: int = 0
    message_count: int = 0
    messages_by_protocol: dict[str, int] = Field(default_factory=dict)
    duplicate_count: int = 0
    error_count: int = 0
    last_error: Optional[str] = None
    last_error_at: Optional[str] = None
    last_error_protocol: Optional[str] = None
    last_message_at: Optional[str] = None
    last_heartbeat_at: Optional[str] = None
    last_protocol: Optional[str] = None
    offline_queue_depth: Optional[int] = None
    edge_retransmissions: Optional[int] = None
    edge_error_count: Optional[int] = None
    edge_adapter_state: Optional[str] = None
    edge_reported_at: Optional[str] = None
    unsupported_features: list[str] = Field(default_factory=list)
