"""
app/modules/device_templates/models/device_template_sensor.py

Reusable sensor blueprint attached to a DeviceTemplateVersion (Phase 5A.3.2-B).

Mirrors Sensor columns and reuses the ModbusRegisterMapping JSON representation
from app.modules.sensors.schemas.sensor where compatible.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel
from app.modules.device_templates.constants import VALID_SENSOR_DATA_TYPES

if TYPE_CHECKING:
    from app.modules.device_templates.models.device_template_version import DeviceTemplateVersion


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class DeviceTemplateSensor(BaseModel):
    __tablename__ = "device_template_sensors"

    __table_args__ = (
        UniqueConstraint(
            "template_version_id",
            "code",
            name="uq_template_sensor_version_code",
        ),
        CheckConstraint(
            "min_value IS NULL OR max_value IS NULL OR min_value <= max_value",
            name="ck_template_sensors_min_max",
        ),
        CheckConstraint(
            "sampling_interval IS NULL OR sampling_interval >= 1",
            name="ck_template_sensors_sampling_interval_positive",
        ),
        CheckConstraint(
            "calibration_scale != 0",
            name="ck_template_sensors_calibration_scale_nonzero",
        ),
        CheckConstraint(
            "display_order >= 0",
            name="ck_template_sensors_display_order_nonneg",
        ),
        CheckConstraint(
            f"data_type IN ({_sql_in(VALID_SENSOR_DATA_TYPES)})",
            name="ck_template_sensors_data_type",
        ),
        Index(
            "ix_template_sensors_version_order",
            "template_version_id",
            "display_order",
        ),
    )

    # ── Parent Template Version ──────────────────────────────────────────────
    # CASCADE deletes sensor rows if an unreferenced DRAFT version is removed.
    # Published/assigned versions are protected by RESTRICT FKs and Phase C rules.
    template_version_id: Mapped[str] = mapped_column(
        ForeignKey("device_template_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # ── Identity (matches Sensor.code / Sensor.name lengths) ─────────────────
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
    sensor_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="CUSTOM",
        server_default="CUSTOM",
    )

    unit: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    # number | boolean | string | json | geo
    data_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="number",
        server_default="number",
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

    # Default polling/sampling interval in seconds.
    sampling_interval: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=5,
        server_default="5",
    )

    # ── Calibration Factors: (RawValue * Scale) + Offset ─────────────────────
    calibration_scale: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=1.0,
        server_default="1.0",
    )

    calibration_offset: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
        server_default="0.0",
    )

    # JSON matching app.modules.sensors.schemas.sensor.ModbusRegisterMapping.
    register_mapping_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # ── Template Behavior & Ordering ─────────────────────────────────────────
    is_required: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("1"),
    )

    display_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    # ── Relationships ────────────────────────────────────────────────────────
    template_version: Mapped["DeviceTemplateVersion"] = relationship(
        "DeviceTemplateVersion",
        back_populates="sensors",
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
