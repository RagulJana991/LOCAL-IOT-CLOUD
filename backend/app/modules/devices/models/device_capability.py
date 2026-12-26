"""
app/modules/devices/models/device_capability.py

Capability declarations for device commands and supported operations.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel

if TYPE_CHECKING:
    from app.modules.devices.models.device import Device


class DeviceCapability(BaseModel):
    __tablename__ = "device_capabilities"

    __table_args__ = (
        UniqueConstraint(
            "device_id",
            "capability_key",
            name="uq_device_capability_key",
        ),
    )

    device_id: Mapped[str] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    capability_key: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
        index=True,
    )

    display_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    category: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="command",
    )

    supported: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    source: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="manual",
    )

    params_schema_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    device: Mapped["Device"] = relationship(
        "Device",
        back_populates="capabilities",
    )
