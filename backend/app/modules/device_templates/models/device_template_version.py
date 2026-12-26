"""
app/modules/device_templates/models/device_template_version.py

Versioned blueprint snapshot for a DeviceTemplate (Phase 5A.3.2-B).

Lifecycle states:
    DRAFT -> PUBLISHED -> DEPRECATED

Immutability contract:
    - Database enforces unique (template_id, version_number) and (template_id, version_label),
      composite (id, template_id) uniqueness for version-pinned enrollment FKs, valid status
      and protocol enums, and RESTRICT deletes while referenced by assignments or enrollments.
    - Service layer (Phase 5A.3.2-C) enforces that PUBLISHED and DEPRECATED version rows and
      their child DeviceTemplateSensor definitions are immutable (updates must create a new
      DRAFT version instead), sets published_at (UTC) and published_by on publish, and strips/
      rejects forbidden deployment-specific or secret fields in JSON columns.

Timestamp policy:
    published_at stores UTC timestamps. Phase C API serializers MUST emit explicit UTC
    offset (+00:00) or trailing 'Z'.
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel
from app.modules.device_templates.constants import (
    TEMPLATE_VERSION_STATUS_DRAFT,
    VALID_CONNECTIVITY_PROTOCOLS,
    VALID_GATEWAY_TRANSPORTS,
    VALID_MANAGEMENT_METHODS,
    VALID_TEMPLATE_VERSION_STATUSES,
)

if TYPE_CHECKING:
    from app.modules.device_templates.models.device_template import DeviceTemplate
    from app.modules.device_templates.models.device_template_assignment import (
        DeviceTemplateAssignment,
    )
    from app.modules.device_templates.models.device_template_sensor import DeviceTemplateSensor
    from app.modules.users.models.user import User


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class DeviceTemplateVersion(BaseModel):
    __tablename__ = "device_template_versions"

    __table_args__ = (
        UniqueConstraint(
            "template_id",
            "version_number",
            name="uq_template_version_template_number",
        ),
        UniqueConstraint(
            "template_id",
            "version_label",
            name="uq_template_version_template_label",
        ),
        # Enables composite FKs from enrollment tables to verify version belongs to template.
        UniqueConstraint(
            "id",
            "template_id",
            name="uq_template_version_id_template",
        ),
        CheckConstraint(
            "version_number >= 1",
            name="ck_template_versions_number_positive",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(VALID_TEMPLATE_VERSION_STATUSES)})",
            name="ck_template_versions_status",
        ),
        CheckConstraint(
            f"connectivity_protocol IN ({_sql_in(VALID_CONNECTIVITY_PROTOCOLS)})",
            name="ck_template_versions_connectivity_protocol",
        ),
        CheckConstraint(
            "gateway_transport_protocol IS NULL OR "
            f"gateway_transport_protocol IN ({_sql_in(VALID_GATEWAY_TRANSPORTS)})",
            name="ck_template_versions_gateway_transport",
        ),
        CheckConstraint(
            f"management_method IN ({_sql_in(VALID_MANAGEMENT_METHODS)})",
            name="ck_template_versions_management_method",
        ),
        Index("ix_template_versions_template_status", "template_id", "status"),
    )

    # ── Parent Template ──────────────────────────────────────────────────────
    template_id: Mapped[str] = mapped_column(
        ForeignKey("device_templates.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # ── Version Identity ─────────────────────────────────────────────────────
    version_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    version_label: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    # ── Reusable Protocol & Management Profile ───────────────────────────────
    # MQTT | HTTP | COAP | WEBSOCKET | MODBUS_TCP | MODBUS_RTU | OPC_UA
    connectivity_protocol: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
    )

    # Optional northbound gateway-to-cloud transport (MQTT | HTTP | COAP | WEBSOCKET)
    gateway_transport_protocol: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    # VES_MANAGED | SSH_MANAGED | GATEWAY_MANAGED | EXTERNALLY_MANAGED | MANUAL
    management_method: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="MANUAL",
        server_default="MANUAL",
    )

    # Reusable protocol defaults only — NEVER store secrets, IPs, serials, or UUIDs.
    protocol_config_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Reusable capability declarations (JSON array of strings or capability objects).
    capabilities_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # Optional JSON Schema describing allowed deployment-specific metadata.
    metadata_schema_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # ── Lifecycle & Publication Metadata ─────────────────────────────────────
    # DRAFT | PUBLISHED | DEPRECATED
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=TEMPLATE_VERSION_STATUS_DRAFT,
        server_default=TEMPLATE_VERSION_STATUS_DRAFT,
        index=True,
    )

    # UTC timestamp when the version was transitioned to PUBLISHED.
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    published_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    change_notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # ── Relationships ────────────────────────────────────────────────────────
    template: Mapped["DeviceTemplate"] = relationship(
        "DeviceTemplate",
        back_populates="versions",
        lazy="select",
    )

    publisher: Mapped["User | None"] = relationship(
        "User",
        foreign_keys=[published_by],
        lazy="select",
    )

    sensors: Mapped[list["DeviceTemplateSensor"]] = relationship(
        "DeviceTemplateSensor",
        back_populates="template_version",
        cascade="all, delete-orphan",
        order_by="DeviceTemplateSensor.display_order",
        lazy="select",
    )

    assignments: Mapped[list["DeviceTemplateAssignment"]] = relationship(
        "DeviceTemplateAssignment",
        back_populates="template_version",
        lazy="select",
    )

    @property
    def protocol_config(self) -> dict[str, Any] | None:
        if not self.protocol_config_json:
            return None
        try:
            loaded = json.loads(self.protocol_config_json)
            return loaded if isinstance(loaded, dict) else None
        except Exception:
            return None

    @property
    def capabilities(self) -> list[Any]:
        if not self.capabilities_json:
            return []
        try:
            loaded = json.loads(self.capabilities_json)
            return loaded if isinstance(loaded, list) else []
        except Exception:
            return []

    @property
    def metadata_schema(self) -> dict[str, Any] | None:
        if not self.metadata_schema_json:
            return None
        try:
            loaded = json.loads(self.metadata_schema_json)
            return loaded if isinstance(loaded, dict) else None
        except Exception:
            return None
