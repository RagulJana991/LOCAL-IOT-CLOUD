"""
app/modules/sensors/models/sensor.py

Sensor — measurable signal/stream exposed by a Device.
Every sensor belongs to a Device.
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel

if TYPE_CHECKING:
    from app.modules.devices.models.device import Device
    from app.modules.rules.models.rule import Rule


class Sensor(BaseModel):
    __tablename__ = "sensors"

    # ── Composite Unique Constraint ──────────────────────────────────────────
    # code is unique within a device, not globally.
    __table_args__ = (
        UniqueConstraint(
            "device_id",
            "code",
            name="uq_sensor_device_code",
        ),
        CheckConstraint(
            "source IN ('MANUAL', 'TEMPLATE', 'ENROLLMENT')",
            name="ck_sensors_source",
        ),
    )

    # ── Parent ───────────────────────────────────────────────────────────────
    # UUID FK → devices.id
    device_id: Mapped[str] = mapped_column(
        ForeignKey("devices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # ── Identity ─────────────────────────────────────────────────────────────
    # code is NOT globally unique — uniqueness is scoped to device_id
    code: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        index=True,
    )

    # ── Sensor Classification ────────────────────────────────────────────────
    # TEMPERATURE, HUMIDITY, PH, NPK, CUSTOM, etc.
    sensor_type: Mapped[str] = mapped_column(
        String(50),
        default="CUSTOM",
        nullable=False,
    )

    unit: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    # NUMBER, BOOLEAN, STRING, JSON, GEO
    data_type: Mapped[str] = mapped_column(
        String(20),
        default="number",
        nullable=False,
    )

    # ── Operational Boundaries ───────────────────────────────────────────────
    min_value: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    max_value: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    default_value: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    # In seconds (e.g. 5 means telemetry read every 5 seconds)
    sampling_interval: Mapped[int | None] = mapped_column(
        Integer,
        default=5,
        nullable=True,
    )

    # ── Calibration Factors ──────────────────────────────────────────────────
    # Telemetry value is calculated as: (RawValue * Scale) + Offset
    calibration_offset: Mapped[float] = mapped_column(
        Float,
        default=0.0,
        nullable=False,
    )

    calibration_scale: Mapped[float] = mapped_column(
        Float,
        default=1.0,
        nullable=False,
    )

    # Optional JSON register mapping for industrial protocols (e.g. Modbus TCP/RTU, OPC UA)
    register_mapping_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # ── Status & Dynamic Readings ────────────────────────────────────────────
    status: Mapped[str] = mapped_column(
        String(20),
        default="ACTIVE",
        nullable=False,
        index=True,
    )

    last_reading_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
    )

    # ── Template Provenance (Phase 5A.3.2-E) ─────────────────────────────────
    # MANUAL | TEMPLATE | ENROLLMENT
    source: Mapped[str] = mapped_column(
        String(20),
        default="MANUAL",
        server_default="MANUAL",
        nullable=False,
        index=True,
    )

    template_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("device_template_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    template_sensor_id: Mapped[str | None] = mapped_column(
        ForeignKey("device_template_sensors.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    device: Mapped["Device"] = relationship(  # type: ignore[name-defined]
        "Device",
        back_populates="sensors",
    )

    rules: Mapped[list[Rule]] = relationship(
        "Rule",
        back_populates="sensor",
        cascade="all, delete-orphan",
        lazy="select",
    )

    @property
    def register_mapping(self) -> dict[str, Any] | None:
        if not self.register_mapping_json:
            return None
        try:
            loaded = json.loads(self.register_mapping_json)
            return loaded if isinstance(loaded, dict) else None
        except Exception:
            return None
