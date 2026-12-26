"""
app/modules/device_templates/models/device_template.py

Reusable, project-scoped device template catalog entry (Phase 5A.3.2-B).

Hierarchy:
    Organization -> Tenant -> Project -> DeviceTemplate
        -> DeviceTemplateVersion -> DeviceTemplateSensor
                                 -> DeviceTemplateAssignment -> Device
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel
from app.modules.device_templates.constants import (
    TEMPLATE_STATUS_ACTIVE,
    VALID_DEVICE_CATEGORIES,
    VALID_TEMPLATE_STATUSES,
)

if TYPE_CHECKING:
    from app.modules.device_templates.models.device_template_version import DeviceTemplateVersion
    from app.modules.projects.models.project import Project
    from app.modules.users.models.user import User


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


class DeviceTemplate(BaseModel):
    __tablename__ = "device_templates"

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "code",
            name="uq_device_template_project_code",
        ),
        # Enables composite FKs from enrollment tables to guarantee same-project references.
        UniqueConstraint(
            "id",
            "project_id",
            name="uq_device_template_id_project",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(VALID_TEMPLATE_STATUSES)})",
            name="ck_device_templates_status",
        ),
        CheckConstraint(
            f"device_category IN ({_sql_in(VALID_DEVICE_CATEGORIES)})",
            name="ck_device_templates_category",
        ),
        Index("ix_device_templates_project_status", "project_id", "status"),
    )

    # ── Ownership (Organization -> Tenant -> Project -> Template) ───────────
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # ── Identity ─────────────────────────────────────────────────────────────
    code: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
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

    # ── Classification ───────────────────────────────────────────────────────
    # VIRTUAL | EMBEDDED | LINUX | INDUSTRIAL | UNCLASSIFIED
    device_category: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="UNCLASSIFIED",
        server_default="UNCLASSIFIED",
        index=True,
    )

    manufacturer: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    model: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    # ACTIVE | INACTIVE | DEPRECATED | ARCHIVED
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=TEMPLATE_STATUS_ACTIVE,
        server_default=TEMPLATE_STATUS_ACTIVE,
        index=True,
    )

    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # ── Relationships ────────────────────────────────────────────────────────
    project: Mapped["Project"] = relationship(
        "Project",
        lazy="select",
    )

    creator: Mapped["User | None"] = relationship(
        "User",
        foreign_keys=[created_by],
        lazy="select",
    )

    versions: Mapped[list["DeviceTemplateVersion"]] = relationship(
        "DeviceTemplateVersion",
        back_populates="template",
        order_by="DeviceTemplateVersion.version_number",
        lazy="select",
    )
