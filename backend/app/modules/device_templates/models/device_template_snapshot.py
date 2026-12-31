"""
app/modules/device_templates/models/device_template_snapshot.py

Immutable configuration snapshots captured before template version upgrades
or controlled rollbacks (Phase 5A.3.2-F).

Security boundary:
    Snapshots capture reusable configuration state, sensor provenance,
    register mappings, calibration factors, sanitized protocol config,
    capabilities, and assignment references. Plaintext credentials, tokens,
    passwords, private keys, and raw secrets MUST NEVER be stored here.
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
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel
from app.modules.device_templates.constants import (
    SNAPSHOT_TYPE_PRE_UPGRADE,
    VALID_SNAPSHOT_TYPES,
)

if TYPE_CHECKING:
    from app.modules.device_templates.models.device_template_assignment import (
        DeviceTemplateAssignment,
    )
    from app.modules.device_templates.models.device_template_version import (
        DeviceTemplateVersion,
    )
    from app.modules.devices.models.device import Device
    from app.modules.users.models.user import User


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class DeviceTemplateSnapshot(BaseModel):
    __tablename__ = "device_template_snapshots"

    __table_args__ = (
        CheckConstraint(
            f"snapshot_type IN ({_sql_in(VALID_SNAPSHOT_TYPES)})",
            name="ck_template_snapshots_type",
        ),
        CheckConstraint(
            "restored_count >= 0",
            name="ck_template_snapshots_restored_count_nonneg",
        ),
        Index(
            "ix_template_snapshots_device_created",
            "device_id",
            "created_at",
        ),
        Index(
            "ix_template_snapshots_device_type",
            "device_id",
            "snapshot_type",
        ),
    )

    # ── Target Device ────────────────────────────────────────────────────────
    device_id: Mapped[str] = mapped_column(
        ForeignKey("devices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # ── Assignment reference captured at snapshot time ───────────────────────
    assignment_id: Mapped[str | None] = mapped_column(
        ForeignKey("device_template_assignments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # ── Template version captured in this snapshot ───────────────────────────
    template_version_id: Mapped[str] = mapped_column(
        ForeignKey("device_template_versions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # ── Target version being upgraded to / rolled back from ──────────────────
    target_template_version_id: Mapped[str | None] = mapped_column(
        ForeignKey("device_template_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # ── Snapshot classification & integrity ──────────────────────────────────
    # PRE_UPGRADE | PRE_ROLLBACK | MANUAL
    snapshot_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=SNAPSHOT_TYPE_PRE_UPGRADE,
        server_default=SNAPSHOT_TYPE_PRE_UPGRADE,
    )

    snapshot_reason: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    # SHA-256 hex digest of canonical snapshot_json
    snapshot_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    # Canonical JSON payload (NO plaintext secrets or credentials)
    snapshot_json: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    # ── Author & Restoration Tracking ────────────────────────────────────────
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    restored_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    restored_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    restored_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    # ── Relationships ────────────────────────────────────────────────────────
    device: Mapped["Device"] = relationship(
        "Device",
        lazy="select",
    )

    assignment: Mapped["DeviceTemplateAssignment | None"] = relationship(
        "DeviceTemplateAssignment",
        foreign_keys=[assignment_id],
        lazy="select",
    )

    template_version: Mapped["DeviceTemplateVersion"] = relationship(
        "DeviceTemplateVersion",
        foreign_keys=[template_version_id],
        lazy="select",
    )

    target_template_version: Mapped["DeviceTemplateVersion | None"] = relationship(
        "DeviceTemplateVersion",
        foreign_keys=[target_template_version_id],
        lazy="select",
    )

    creator: Mapped["User | None"] = relationship(
        "User",
        foreign_keys=[created_by],
        lazy="select",
    )

    restorer: Mapped["User | None"] = relationship(
        "User",
        foreign_keys=[restored_by],
        lazy="select",
    )

    @property
    def snapshot_data(self) -> dict[str, Any]:
        if not self.snapshot_json:
            return {}
        try:
            loaded = json.loads(self.snapshot_json)
            return loaded if isinstance(loaded, dict) else {}
        except Exception:
            return {}
