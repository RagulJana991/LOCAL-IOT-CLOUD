"""
app/modules/ota/models/firmware.py

Firmware model — stores binary metadata, hardware compatibility,
cryptographic signatures, and release lifecycle states.
"""

from __future__ import annotations

import enum
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import CHAR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel

if TYPE_CHECKING:
    from app.modules.organizations.models.organization import Organization
    from app.modules.users.models.user import User


class FirmwareStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    VERIFIED = "VERIFIED"
    RELEASED = "RELEASED"
    REVOKED = "REVOKED"


class Firmware(BaseModel):
    __tablename__ = "firmwares"

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "target_device_type",
            "version",
            name="uq_firmware_org_device_version",
        ),
        Index(
            "ix_firmware_target_lookup",
            "organization_id",
            "target_device_type",
            "status",
        ),
    )

    # ── Ownership & Tenant Isolation ─────────────────────────────────────────
    organization_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # ── Identity & Release Metadata ──────────────────────────────────────────
    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        index=True,
    )

    version: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    changelog: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # ── Hardware Compatibility ───────────────────────────────────────────────
    target_device_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )

    target_hardware_version: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        index=True,
    )

    # ── Artifact Storage Reference ───────────────────────────────────────────
    file_path: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    original_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    file_size_bytes: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    # ── Integrity & Authenticity ─────────────────────────────────────────────
    checksum_sha256: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )

    signature: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    signature_algorithm: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    # ── Lifecycle Status ─────────────────────────────────────────────────────
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=FirmwareStatus.DRAFT.value,
        index=True,
    )

    # ── Audit Trail ──────────────────────────────────────────────────────────
    created_by: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # ── Relationships ────────────────────────────────────────────────────────
    organization: Mapped["Organization"] = relationship(
        "Organization",
    )

    creator: Mapped["User | None"] = relationship(
        "User",
    )
