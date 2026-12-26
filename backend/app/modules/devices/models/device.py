"""
app/modules/devices/models/device.py

Device — individual IoT devices connected via edge gateways or directly.
Every device belongs to a Gateway.
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel
from app.modules.device_provisioning.models.device_connection import DeviceConnection

if TYPE_CHECKING:
    from app.modules.devices.models.device_capability import DeviceCapability
    from app.modules.devices.models.device_protocol_config import DeviceProtocolConfig
    from app.modules.sensors.models.sensor import Sensor


class Device(BaseModel):
    __tablename__ = "devices"

    # ── Composite Unique Constraints ─────────────────────────────────────────
    # code and external_device_id are unique within a gateway, not globally.
    __table_args__ = (
        UniqueConstraint(
            "gateway_id",
            "code",
            name="uq_device_gateway_code",
        ),
        UniqueConstraint(
            "gateway_id",
            "external_device_id",
            name="uq_device_gateway_external_id",
        ),
    )

    # ── Parent ───────────────────────────────────────────────────────────────
    # UUID FK → gateways.id
    gateway_id: Mapped[str] = mapped_column(
        ForeignKey("gateways.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # ── Identity ─────────────────────────────────────────────────────────────
    code: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    # Persistent external identity (independent of IP address) for auto-enrolled devices.
    external_device_id: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        index=True,
    )

    # Enrollment lifecycle (separate from Device.status and northbound/southbound runtime states).
    # NULL for manually created legacy devices; PENDING | PROVISIONING | PROVISIONED | ACTIVE | FAILED | SUSPENDED | REVOKED
    enrollment_status: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        index=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # ── Classification & Management Profile ──────────────────────────────────
    device_type: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    # VIRTUAL | EMBEDDED | LINUX | INDUSTRIAL | UNCLASSIFIED
    device_category: Mapped[str] = mapped_column(
        String(30),
        default="UNCLASSIFIED",
        server_default="UNCLASSIFIED",
        nullable=False,
        index=True,
    )

    # VES_MANAGED | SSH_MANAGED | GATEWAY_MANAGED | EXTERNALLY_MANAGED | MANUAL
    management_method: Mapped[str] = mapped_column(
        String(30),
        default="MANUAL",
        server_default="MANUAL",
        nullable=False,
        index=True,
    )

    # MQTT | HTTP | COAP | WEBSOCKET | MODBUS_TCP | MODBUS_RTU | OPC_UA
    connectivity_protocol: Mapped[str] = mapped_column(
        String(30),
        default="MQTT",
        server_default="MQTT",
        nullable=False,
        index=True,
    )

    # Optional gateway-to-cloud transport (e.g. MQTT/HTTP when device_protocol is MODBUS_TCP)
    gateway_transport_protocol: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    # PUSH | POLLING
    communication_mode: Mapped[str] = mapped_column(
        String(20),
        default="PUSH",
        server_default="PUSH",
        nullable=False,
    )

    # Optional JSON metadata for VES simulation / sensor mapping parameters
    virtual_config_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # ── Device Specifications ────────────────────────────────────────────────
    manufacturer: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    model: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    serial_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    firmware_version: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    hardware_version: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    mac_address: Mapped[str | None] = mapped_column(
        String(17),
        nullable=True,
    )

    ip_address: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
    )

    # ── Status & Heartbeat ───────────────────────────────────────────────────
    status: Mapped[str] = mapped_column(
        String(20),
        default="ACTIVE",
        nullable=False,
        index=True,
    )

    last_seen: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    gateway: Mapped["Gateway"] = relationship(  # type: ignore[name-defined]
        "Gateway",
        back_populates="devices",
    )

    sensors: Mapped[list[Sensor]] = relationship(
        "Sensor",
        back_populates="device",
        cascade="all, delete-orphan",
        lazy="select",
    )

    credentials = relationship(
        "DeviceCredential",
        back_populates="device",
        cascade="all, delete-orphan",
    )

    connection = relationship(
        "DeviceConnection",
        back_populates="device",
        uselist=False,
        cascade="all, delete-orphan",
    )

    protocol_config: Mapped[DeviceProtocolConfig | None] = relationship(
        "DeviceProtocolConfig",
        back_populates="device",
        uselist=False,
        cascade="all, delete-orphan",
    )

    capabilities: Mapped[list[DeviceCapability]] = relationship(
        "DeviceCapability",
        back_populates="device",
        cascade="all, delete-orphan",
        lazy="select",
    )

    @property
    def virtual_config(self) -> dict[str, Any] | None:
        if not self.virtual_config_json:
            return None
        try:
            loaded = json.loads(self.virtual_config_json)
            return loaded if isinstance(loaded, dict) else None
        except Exception:
            return None
