"""
app/modules/device_templates/models/device_template_assignment.py

Tracks version-pinned assignments of DeviceTemplateVersions to Devices (Phase 5A.3.2-B).

Single ACTIVE assignment invariant (MySQL 8.4 + SQLite 3.31+ compatible):
    Uses a STORED generated column:
        active_device_id = CASE WHEN status = 'ACTIVE' THEN device_id ELSE NULL END
    with a UNIQUE constraint `uq_template_assignment_active_device` on `active_device_id`.

    Why this works:
      - When status='ACTIVE', active_device_id equals device_id, so a second ACTIVE row
        for the same device is rejected at the database level.
      - When status IN ('SUPERSEDED', 'REMOVED'), active_device_id is NULL; UNIQUE allows
        arbitrarily many NULL values, preserving full historical assignment records.
      - device_id uses ON DELETE RESTRICT so MySQL 8.4 permits the STORED generated column
        referencing device_id (MySQL forbids CASCADE/SET NULL actions on FK base columns of
        STORED generated columns). Explicit bottom-up deletion is handled in hard_delete.py.

Cross-project enforcement:
    `device_template_assignments` intentionally avoids duplicating `project_id`.
    Phase C service layer MUST verify that:
        device.gateway.project_id == template_version.template.project_id
    within the caller's TenantGuard AccessScope before inserting or modifying rows.

Timestamp policy:
    assigned_at and ended_at store UTC timestamps. Phase C API serializers MUST emit
    explicit UTC offset (+00:00) or trailing 'Z'.
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import CHAR
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database.base import BaseModel
from app.modules.device_templates.constants import (
    APPLICATION_STATUS_ASSIGNED_ONLY,
    ASSIGNMENT_SOURCE_MANUAL,
    ASSIGNMENT_STATUS_ACTIVE,
    VALID_APPLICATION_STATUSES,
    VALID_ASSIGNMENT_SOURCES,
    VALID_ASSIGNMENT_STATUSES,
)

if TYPE_CHECKING:
    from app.modules.device_templates.models.device_template_version import DeviceTemplateVersion
    from app.modules.devices.models.device import Device
    from app.modules.users.models.user import User


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class DeviceTemplateAssignment(BaseModel):
    __tablename__ = "device_template_assignments"

    __table_args__ = (
        # At most ONE ACTIVE assignment per device; unlimited SUPERSEDED/REMOVED history.
        UniqueConstraint(
            "active_device_id",
            name="uq_template_assignment_active_device",
        ),
        CheckConstraint(
            f"assignment_source IN ({_sql_in(VALID_ASSIGNMENT_SOURCES)})",
            name="ck_template_assignments_source",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(VALID_ASSIGNMENT_STATUSES)})",
            name="ck_template_assignments_status",
        ),
        CheckConstraint(
            "status != 'ACTIVE' OR ended_at IS NULL",
            name="ck_template_assignments_active_not_ended",
        ),
        CheckConstraint(
            f"application_status IN ({_sql_in(VALID_APPLICATION_STATUSES)})",
            name="ck_template_assignments_application_status",
        ),
        UniqueConstraint(
            "idempotency_key",
            name="uq_template_assignment_idempotency_key",
        ),
        Index(
            "ix_template_assignments_device_status",
            "device_id",
            "status",
        ),
        Index(
            "ix_template_assignments_version_status",
            "template_version_id",
            "status",
        ),
        Index(
            "ix_template_assignments_application_status",
            "application_status",
        ),
    )

    # ── Target Device (RESTRICT required for MySQL STORED generated column) ──
    device_id: Mapped[str] = mapped_column(
        ForeignKey("devices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # ── Assigned Template Version (RESTRICT protects versions with history) ──
    template_version_id: Mapped[str] = mapped_column(
        ForeignKey("device_template_versions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # ── Audit / Lifecycle ────────────────────────────────────────────────────
    assigned_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # UTC timestamp when this template assignment took effect.
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # MANUAL | ENROLLMENT | UPGRADE | ROLLBACK
    assignment_source: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ASSIGNMENT_SOURCE_MANUAL,
        server_default=ASSIGNMENT_SOURCE_MANUAL,
    )

    # ACTIVE | SUPERSEDED | REMOVED
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ASSIGNMENT_STATUS_ACTIVE,
        server_default=ASSIGNMENT_STATUS_ACTIVE,
        index=True,
    )

    # UTC timestamp when this assignment was superseded or removed (NULL while ACTIVE).
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Stored generated column enforcing one ACTIVE row per device in MySQL 8.4 and SQLite.
    active_device_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        Computed(
            "CASE WHEN status = 'ACTIVE' THEN device_id ELSE NULL END",
            persisted=True,
        ),
        nullable=True,
    )

    # ── Phase 5A.3.2-E Configuration Application Tracking ────────────────────
    # ASSIGNED_ONLY | APPLIED | PARTIAL | FAILED
    application_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default=APPLICATION_STATUS_ASSIGNED_ONLY,
        server_default=APPLICATION_STATUS_ASSIGNED_ONLY,
    )

    applied_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    applied_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    configuration_fingerprint: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    applied_summary_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )

    # ── Relationships ────────────────────────────────────────────────────────
    device: Mapped["Device"] = relationship(
        "Device",
        lazy="select",
    )

    template_version: Mapped["DeviceTemplateVersion"] = relationship(
        "DeviceTemplateVersion",
        back_populates="assignments",
        lazy="select",
    )

    assigner: Mapped["User | None"] = relationship(
        "User",
        foreign_keys=[assigned_by],
        lazy="select",
    )

    applier: Mapped["User | None"] = relationship(
        "User",
        foreign_keys=[applied_by],
        lazy="select",
    )

    @property
    def applied_summary(self) -> dict[str, Any] | None:
        if not self.applied_summary_json:
            return None
        try:
            loaded = json.loads(self.applied_summary_json)
            return loaded if isinstance(loaded, dict) else None
        except Exception:
            return None
