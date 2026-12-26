"""
app/modules/sensors/schemas/sensor.py

Pydantic schemas for the Sensor module.

Schema hierarchy
----------------
SensorBase          — shared fields (Create + Response)
SensorCreate        — input for POST /devices/{device_id}/sensors/
SensorUpdate        — input for PATCH /sensors/{sensor_id} (all optional)
SensorResponse      — full record returned to the caller
SensorSummary       — lightweight item inside list responses
SensorFilter        — query params for GET /devices/{device_id}/sensors/
SensorListResponse  — paginated list envelope
"""

from datetime import datetime
import math
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.constants import DataType
from app.shared.iot import MeasurementUnit, SensorType

# ---------------------------------------------------------------------------
# Valid status values (mirrors the model column)
# ---------------------------------------------------------------------------

VALID_STATUSES = {"ACTIVE", "INACTIVE", "SUSPENDED", "TRIAL", "EXPIRED"}
STATUS_PATTERN = "^(ACTIVE|INACTIVE|SUSPENDED|TRIAL|EXPIRED)$"

REGISTER_COUNT_BY_TYPE: dict[str, int] = {
    "bool": 1,
    "uint16": 1,
    "int16": 1,
    "uint32": 2,
    "int32": 2,
    "float32": 2,
}


class ModbusRegisterMapping(BaseModel):
    """Per-sensor industrial register mapping for gateway-managed polling."""

    protocol: Literal["MODBUS_TCP", "MODBUS_RTU", "OPC_UA"] = "MODBUS_TCP"
    unit_id: int = Field(1, ge=1, le=247, description="Modbus unit/slave ID")
    function_code: Literal[1, 2, 3, 4] = Field(3, description="Modbus function code (1=Coil, 2=Discrete, 3=Holding, 4=Input)")
    register_address: int = Field(..., ge=0, le=65535, description="Base register address")
    register_offset: int = Field(0, ge=0, le=65535, description="Optional offset added to base register address")
    register_count: int = Field(1, ge=1, le=125, description="Number of registers to read")
    data_type: Literal["uint16", "int16", "uint32", "int32", "float32", "bool"] = "uint16"
    word_order: Literal["big", "little"] = "big"
    byte_order: Literal["big", "little"] = "big"
    scale: float = Field(1.0, description="Multiplier applied to raw register value")
    offset: float = Field(0.0, description="Additive offset applied after scaling")
    polling_interval_sec: Optional[int] = Field(None, ge=1, le=86400, description="Optional per-sensor polling interval override")

    @field_validator("scale", "offset")
    @classmethod
    def validate_finite_factor(cls, val: float) -> float:
        if not math.isfinite(val):
            raise ValueError("Register scale and offset must be finite numbers.")
        return val

    @model_validator(mode="after")
    def validate_register_bounds(self) -> "ModbusRegisterMapping":
        min_count = REGISTER_COUNT_BY_TYPE.get(self.data_type, 1)
        if self.register_count < min_count:
            self.register_count = min_count
        effective_end = self.register_address + self.register_offset + self.register_count - 1
        if effective_end > 65535:
            raise ValueError("Effective Modbus register range exceeds 65535.")
        return self


# ---------------------------------------------------------------------------
# Base — shared fields
# ---------------------------------------------------------------------------

class SensorBase(BaseModel):
    code: str = Field(..., min_length=2, max_length=20, description="Short unique code within the device")
    name: str = Field(..., min_length=3, max_length=150)
    sensor_type: str = Field(SensorType.CUSTOM.value, description="Primary type of the sensor")
    unit: Optional[str] = Field(None, description="Standard or custom measurement unit symbol")
    data_type: str = Field(DataType.NUMBER.value, description="Telemetry data type (e.g. number)")

    # Boundaries
    min_value: Optional[float] = Field(None, description="Optional minimum boundary")
    max_value: Optional[float] = Field(None, description="Optional maximum boundary")
    default_value: Optional[str] = Field(None, max_length=255, description="Default reading value as string")

    # Sampling & Calibration
    sampling_interval: Optional[int] = Field(5, ge=1, description="Interval in seconds between readings")
    calibration_offset: float = Field(0.0, description="Calibration offset additive factor")
    calibration_scale: float = Field(1.0, description="Calibration scale multiplier factor")
    register_mapping: Optional[ModbusRegisterMapping] = Field(
        None,
        description="Optional industrial register mapping for gateway-managed Modbus devices",
    )

    @field_validator("unit", mode="before")
    @classmethod
    def sanitize_unit(cls, v: Any) -> Any:
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return None
        return v


# ---------------------------------------------------------------------------
# Create — POST /devices/{device_id}/sensors/
# ---------------------------------------------------------------------------

class SensorCreate(SensorBase):
    """
    Payload for creating a new sensor.

    device_id is supplied by the URL path parameter, not the body.
    status is declared here so model_dump() always includes it — prevents column default fallback.
    """
    status: str = Field(
        "ACTIVE",
        pattern=STATUS_PATTERN,
        description="Initial lifecycle status",
    )


# ---------------------------------------------------------------------------
# Update — PATCH /sensors/{sensor_id} (all fields optional)
# ---------------------------------------------------------------------------

class SensorUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=3, max_length=150)
    sensor_type: Optional[str] = None
    unit: Optional[str] = None
    data_type: Optional[str] = None

    min_value: Optional[float] = None
    max_value: Optional[float] = None
    default_value: Optional[str] = Field(None, max_length=255)

    sampling_interval: Optional[int] = Field(None, ge=1)
    calibration_offset: Optional[float] = None
    calibration_scale: Optional[float] = None
    register_mapping: Optional[ModbusRegisterMapping] = None

    status: Optional[str] = Field(None, pattern=STATUS_PATTERN)

    @field_validator("unit", mode="before")
    @classmethod
    def sanitize_unit(cls, v: Any) -> Any:
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return None
        return v


# ---------------------------------------------------------------------------
# Response — full record
# ---------------------------------------------------------------------------

class SensorResponse(SensorBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    device_id: str
    status: str
    last_reading_at: Optional[datetime] = None

    # Audit
    created_at: datetime
    updated_at: datetime
    is_active: bool


# ---------------------------------------------------------------------------
# Summary — lightweight item in list responses
# ---------------------------------------------------------------------------

class SensorSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    device_id: str
    code: str
    name: str
    status: str
    sensor_type: str
    unit: Optional[str] = None
    register_mapping: Optional[ModbusRegisterMapping] = None
    is_active: bool

    @field_validator("unit", mode="before")
    @classmethod
    def sanitize_unit(cls, v: Any) -> Any:
        if isinstance(v, str):
            v = v.strip()
            if not v:
                return None
        return v


# ---------------------------------------------------------------------------
# Filter — query parameters for GET /devices/{device_id}/sensors/
# ---------------------------------------------------------------------------

class SensorFilter(BaseModel):
    """Query parameters accepted by the list_sensors endpoint."""
    search: Optional[str] = Field(None, description="Keyword search on name, code")
    status: Optional[str] = Field(None, pattern=STATUS_PATTERN, description="Filter by status")
    sensor_type: Optional[str] = Field(None, description="Filter by sensor type string")
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=200)


# ---------------------------------------------------------------------------
# Paginated list response
# ---------------------------------------------------------------------------

class SensorListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    total_pages: int
    items: list[SensorSummary]
