"""
app/modules/devices/models/device_protocol_config.py

Stores typed, validated protocol connection settings separately from device identity.
Never stores plaintext passwords or API key secrets.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel

if TYPE_CHECKING:
    from app.modules.devices.models.device import Device


class DeviceProtocolConfig(BaseModel):
    __tablename__ = "device_protocol_configs"

    device_id: Mapped[str] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    # MQTT | HTTP | COAP | WEBSOCKET | MODBUS_TCP | MODBUS_RTU | OPC_UA | SSH
    protocol: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
    )

    # PUSH | POLLING
    communication_mode: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="PUSH",
    )

    # Non-secret reference to DeviceCredential.key_id or external secret alias
    credential_ref: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    # Validated JSON configuration for the selected protocol
    config_json: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="{}",
    )

    last_validated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
    )

    last_validation_status: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    last_validation_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    device: Mapped["Device"] = relationship(
        "Device",
        back_populates="protocol_config",
    )
