"""
app/modules/telemetry/services/payload_validator.py

Validate the format of incoming raw telemetry messages.
"""

from datetime import datetime, timezone
import math
from typing import Any, Optional, Union

from pydantic import BaseModel, Field, ValidationError, field_validator


class RawTelemetryPayload(BaseModel):
    """
    Standard schema for raw telemetry packages.
    Example:
    {
        "device": "ESP32-001",
        "sensor": "TEMP",
        "value": 31.7,
        "timestamp": "2026-07-12T12:00:01Z",
        "event_id": "evt-123"
    }
    """
    device: str = Field(..., min_length=1, max_length=64, description="Server-resolved device UUID")
    sensor: str = Field(..., min_length=1, max_length=50, description="Registered sensor code")
    value: Union[float, int, bool, str] = Field(..., description="Telemetry reading value")
    timestamp: Optional[str] = Field(None, max_length=64, description="Optional ISO-8601 timestamp")
    event_id: Optional[str] = Field(None, min_length=1, max_length=128, description="Optional event ID")

    @field_validator("value")
    @classmethod
    def validate_finite_value(cls, val: Union[float, int, bool, str]) -> Union[float, int, bool, str]:
        if isinstance(val, float) and not math.isfinite(val):
            raise ValueError("Telemetry value must be a finite number.")
        return val

    @field_validator("timestamp", mode="before")
    @classmethod
    def validate_timestamp(cls, val: Any) -> Optional[str]:
        if val is None or val == "":
            return None
        if isinstance(val, datetime):
            dt = val.replace(tzinfo=timezone.utc) if val.tzinfo is None else val.astimezone(timezone.utc)
            return dt.isoformat()
        if isinstance(val, str):
            cleaned = val.strip()
            try:
                dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError(f"Invalid ISO-8601 timestamp: '{val}'") from exc
            dt = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
            return dt.isoformat()
        raise ValueError("timestamp must be an ISO-8601 string or datetime.")


class PayloadValidator:

    @staticmethod
    def validate(payload: dict[str, Any]) -> dict[str, Any]:
        """
        Validate payload against schema.
        Returns the parsed dictionary.
        Raises ValueError if validation fails.
        """
        try:
            validated = RawTelemetryPayload(**payload)
            return validated.model_dump()
        except ValidationError as e:
            raise ValueError(f"Invalid telemetry payload: {e.errors()}")
