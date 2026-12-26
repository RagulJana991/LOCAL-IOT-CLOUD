"""
app/modules/telemetry/schemas/telemetry.py

Pydantic schemas for the Telemetry module.
Handles data history queries and JSON validation.
"""

from datetime import datetime, timezone
import math
from typing import Any, Optional, Union

from pydantic import BaseModel, Field, field_validator


TelemetryValue = Union[
    float,
    int,
    bool,
    str,
]


class TelemetryIngestRequest(BaseModel):
    """
    Payload sent by an authenticated physical device.

    Notice that device_id is intentionally NOT accepted here.
    Device identity comes from X-Device-Key / device session.
    """

    sensor: str = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Registered sensor code",
    )

    value: TelemetryValue = Field(
        ...,
        description="Telemetry reading",
    )

    timestamp: datetime | None = Field(
        default=None,
        description="Optional device sample timestamp (ISO-8601)",
    )

    event_id: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=128,
        description="Optional client-generated unique event ID for idempotent retries",
    )

    read_ok: Optional[bool] = Field(
        default=None,
        description="Optional southbound industrial read status; false rejects ingestion as measurement",
    )

    quality: Optional[str] = Field(
        default=None,
        max_length=30,
        description="Optional sample quality tag (e.g. GOOD, BAD, ERROR)",
    )

    @field_validator("value")
    @classmethod
    def validate_finite_value(cls, val: TelemetryValue) -> TelemetryValue:
        if isinstance(val, float) and not math.isfinite(val):
            raise ValueError("Telemetry value must be a finite number.")
        return val

    @field_validator("timestamp")
    @classmethod
    def normalize_timestamp(cls, val: datetime | None) -> datetime | None:
        if val is None:
            return None
        if val.tzinfo is None:
            return val.replace(tzinfo=timezone.utc)
        return val.astimezone(timezone.utc)


class TelemetryIngestResponse(BaseModel):
    status: str
    message: str
    device_id: str
    sensor_code: str
    event_id: Optional[str] = None
    stream_id: Optional[str] = None
    timestamp: Optional[datetime] = None
    enqueued: bool = True
    downstream_persisted: bool = False
    duplicate: bool = False


class DeviceHeartbeatRequest(BaseModel):
    """Optional edge adapter telemetry/queue stats reported during device heartbeat."""

    protocol: Optional[str] = Field(default=None, max_length=30)
    adapter_state: Optional[str] = Field(default=None, max_length=40)
    offline_queue_depth: Optional[int] = Field(default=None, ge=0)
    retransmissions: Optional[int] = Field(default=None, ge=0)
    error_count: Optional[int] = Field(default=None, ge=0)
    messages_sent: Optional[int] = Field(default=None, ge=0)
    last_error: Optional[str] = Field(default=None, max_length=500)
    timestamp: Optional[datetime] = None
    extra: Optional[dict[str, Any]] = None


class DeviceHeartbeatResponse(BaseModel):
    status: str
    device_id: str
    protocol: str
    timestamp: datetime


class DeviceSouthboundStatusRequest(BaseModel):
    """Southbound equipment connectivity & polling health reported by an edge gateway."""

    southbound_protocol: str = Field("MODBUS_TCP", max_length=30)
    uplink_protocol: Optional[str] = Field(default=None, max_length=30)
    state: str = Field(..., max_length=30, description="ONLINE | OFFLINE | ERROR | TIMEOUT | DEGRADED")
    read_ok: bool = True
    host: Optional[str] = Field(default=None, max_length=255)
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    unit_id: Optional[int] = Field(default=None, ge=1, le=247)
    error: Optional[str] = Field(default=None, max_length=500)
    latency_ms: Optional[float] = Field(default=None, ge=0.0)
    successful_reads: Optional[int] = Field(default=None, ge=0)
    failed_reads: Optional[int] = Field(default=None, ge=0)
    timestamp: Optional[datetime] = None


class DeviceSouthboundStatusResponse(BaseModel):
    status: str
    device_id: str
    southbound_protocol: str
    southbound_state: str
    northbound_protocol: str
    timestamp: datetime


class TelemetryPointResponse(BaseModel):
    """Normalized point retrieved from InfluxDB."""
    sensor_code: str
    sensor_name: Optional[str] = None
    sensor_type: str
    unit: Optional[str] = None
    data_type: Optional[str] = None
    value: Union[float, bool, str]
    raw_value: Union[float, bool, str]
    timestamp: datetime
    event_id: Optional[str] = None


class TelemetryLatestResponse(BaseModel):
    """Latest reading for a specific sensor."""
    sensor_code: str
    sensor_name: Optional[str] = None
    sensor_type: str
    unit: Optional[str] = None
    data_type: str
    value: Union[float, bool, str]
    raw_value: Union[float, bool, str]
    timestamp: datetime
    event_id: Optional[str] = None


class TelemetryHistoryResponse(BaseModel):
    """List of historical telemetry points matching query criteria."""
    device_id: str
    sensor_codes: list[str]
    total_points: int
    items: list[TelemetryPointResponse]
