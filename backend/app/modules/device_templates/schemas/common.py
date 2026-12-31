"""
app/modules/device_templates/schemas/common.py

Shared Pydantic v2 helpers (strict UTC datetime serialization & base classes).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, PlainSerializer


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def format_utc_datetime(value: datetime) -> str:
    return _ensure_utc(value).isoformat().replace("+00:00", "Z")


UTCDateTime = Annotated[
    datetime,
    AfterValidator(_ensure_utc),
    PlainSerializer(format_utc_datetime, return_type=str, when_used="json"),
]


class StrictRequestSchema(BaseModel):
    """Base schema for all write requests: rejects unexpected input fields."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TemplateResponseSchema(BaseModel):
    """Base schema for all response DTOs."""

    model_config = ConfigDict(from_attributes=True)
