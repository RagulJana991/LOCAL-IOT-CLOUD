"""
app/modules/device_provisioning/schemas/enrollment.py

Pydantic schemas for Phase 5A.3.1 device identity & enrollment APIs.
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.devices.schemas.device import CONNECTIVITY_PROTOCOL_PATTERN

_EXTERNAL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{1,99}$")
_CAPABILITY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,59}$")


# ---------------------------------------------------------------------------
# Enrollment Token (Admin JWT)
# ---------------------------------------------------------------------------

class EnrollmentTokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(..., min_length=1, max_length=36)
    gateway_id: str = Field(..., min_length=1, max_length=36)
    template_id: Optional[str] = Field(None, min_length=1, max_length=36)
    name: str = Field("Enrollment Token", min_length=1, max_length=150)
    expires_at: Optional[datetime] = Field(
        None,
        description="Explicit UTC expiration timestamp. Defaults to 24 hours from now when omitted.",
    )
    expires_in_hours: Optional[int] = Field(
        None,
        ge=1,
        le=24 * 365,
        description="Alternative relative expiration in hours (ignored if expires_at is provided).",
    )
    max_uses: int = Field(1, ge=1, le=10000)


class EnrollmentTokenResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    token_id: str
    name: str
    project_id: str
    gateway_id: str
    template_id: Optional[str] = None
    expires_at: datetime
    max_uses: int
    used_count: int
    revoked_at: Optional[datetime] = None
    created_by: Optional[str] = None
    is_active: bool
    status: str = Field(..., description="ACTIVE | EXPIRED | EXHAUSTED | REVOKED")
    created_at: datetime
    updated_at: datetime


class EnrollmentTokenCreated(EnrollmentTokenResponse):
    enrollment_token: str = Field(
        ...,
        description="Plaintext enrollment token returned ONLY once at creation time. Store securely.",
    )


# ---------------------------------------------------------------------------
# Device Enrollment Registration (Enrollment Token Header)
# ---------------------------------------------------------------------------

class EnrollmentRegisterRequest(BaseModel):
    # extra="forbid" ensures secrets such as `token` or `enrollment_token` are rejected in request body.
    model_config = ConfigDict(extra="forbid")

    external_device_id: str = Field(..., min_length=2, max_length=100)
    device_name: str = Field(..., min_length=2, max_length=150)
    model: Optional[str] = Field(None, max_length=100)
    firmware_version: Optional[str] = Field(None, max_length=50)
    connectivity_protocol: str = Field("MQTT", pattern=CONNECTIVITY_PROTOCOL_PATTERN)
    capabilities: list[str] = Field(default_factory=list, max_length=50)

    # Optional assertions — if provided, MUST match the token's authorized tenant/project/gateway.
    tenant_id: Optional[str] = Field(None, min_length=1, max_length=36)
    project_id: Optional[str] = Field(None, min_length=1, max_length=36)
    gateway_id: Optional[str] = Field(None, min_length=1, max_length=36)

    @field_validator("external_device_id")
    @classmethod
    def validate_external_device_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not _EXTERNAL_ID_RE.match(cleaned):
            raise ValueError(
                "external_device_id must be 2-100 characters using letters, digits, '.', '_', ':', or '-'."
            )
        return cleaned

    @field_validator("device_name")
    @classmethod
    def validate_device_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("device_name must be at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("capabilities")
    @classmethod
    def validate_capabilities(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in values:
            item = raw.strip().upper()
            if not _CAPABILITY_RE.match(item):
                raise ValueError(f"Invalid capability identifier: '{raw}'.")
            if item not in seen:
                seen.add(item)
                normalized.append(item)
        return normalized


class EnrollmentRegisterResponse(BaseModel):
    enrollment_id: str
    device_id: str
    device_code: str
    external_device_id: str
    device_name: str
    project_id: str
    gateway_id: str
    template_id: Optional[str] = None
    connectivity_protocol: str
    capabilities: list[str]
    status: str
    idempotent_replay: bool = False
    enrolled_at: Optional[datetime] = None
    message: str


class DeviceEnrollmentRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    enrollment_token_id: Optional[str] = None
    project_id: str
    gateway_id: str
    device_id: Optional[str] = None
    external_device_id: str
    device_name: str
    model: Optional[str] = None
    firmware_version: Optional[str] = None
    connectivity_protocol: str
    capabilities: list[str]
    template_id: Optional[str] = None
    status: str
    attempt_count: int
    last_error: Optional[str] = None
    source_ip: Optional[str] = None
    last_attempt_at: Optional[datetime] = None
    enrolled_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
