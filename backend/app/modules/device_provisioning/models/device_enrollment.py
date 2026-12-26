"""
app/modules/device_provisioning/models/device_enrollment.py

Database models for Phase 5A.3.1 automatic device identity & enrollment:
  - DeviceEnrollmentToken: hashed, scoped, expiring, revocable enrollment secrets.
  - DeviceEnrollment: tracks enrollment attempts, idempotency, identity, and lifecycle state.
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import CHAR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel

if TYPE_CHECKING:
    from app.modules.device_templates.models.device_template import DeviceTemplate
    from app.modules.device_templates.models.device_template_version import DeviceTemplateVersion
    from app.modules.devices.models.device import Device
    from app.modules.gateways.models.gateway import Gateway
    from app.modules.projects.models.project import Project


ENROLLMENT_STATUSES = {
    "PENDING",
    "PROVISIONING",
    "PROVISIONED",
    "ACTIVE",
    "FAILED",
    "SUSPENDED",
    "REVOKED",
}


class DeviceEnrollmentToken(BaseModel):
    __tablename__ = "device_enrollment_tokens"

    __table_args__ = (
        ForeignKeyConstraint(
            ["template_id", "project_id"],
            ["device_templates.id", "device_templates.project_id"],
            ondelete="RESTRICT",
            name="fk_enrollment_tokens_template_project",
        ),
        ForeignKeyConstraint(
            ["template_version_id", "template_id"],
            ["device_template_versions.id", "device_template_versions.template_id"],
            ondelete="RESTRICT",
            name="fk_enrollment_tokens_version_template",
        ),
        CheckConstraint(
            "template_version_id IS NULL OR template_id IS NOT NULL",
            name="ck_enrollment_tokens_version_requires_template",
        ),
        Index("ix_enrollment_tokens_project_gateway", "project_id", "gateway_id"),
        Index("ix_enrollment_tokens_active_expires", "is_active", "expires_at"),
        Index("ix_enrollment_tokens_template_project", "template_id", "project_id"),
        Index("ix_enrollment_tokens_template_version", "template_version_id", "template_id"),
    )

    # Public identifier for O(1) lookup (NOT secret).
    token_id: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        unique=True,
        index=True,
    )

    # HMAC-SHA256 hex digest of the enrollment secret. Plaintext is NEVER stored.
    token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        default="Enrollment Token",
        server_default="Enrollment Token",
    )

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    gateway_id: Mapped[str] = mapped_column(
        ForeignKey("gateways.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Nullable reference to a device template (same-project composite FK enforced in DB).
    template_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        nullable=True,
        index=True,
    )

    # Optional version pin; DB enforces version belongs to template_id.
    template_version_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        nullable=True,
        index=True,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    max_uses: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    used_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    project: Mapped["Project"] = relationship("Project", lazy="select")
    gateway: Mapped["Gateway"] = relationship("Gateway", lazy="select")
    template: Mapped["DeviceTemplate | None"] = relationship(
        "DeviceTemplate",
        primaryjoin="and_(DeviceEnrollmentToken.template_id == DeviceTemplate.id, "
        "DeviceEnrollmentToken.project_id == DeviceTemplate.project_id)",
        foreign_keys="[DeviceEnrollmentToken.template_id, DeviceEnrollmentToken.project_id]",
        viewonly=True,
        lazy="select",
    )
    template_version: Mapped["DeviceTemplateVersion | None"] = relationship(
        "DeviceTemplateVersion",
        primaryjoin="and_(DeviceEnrollmentToken.template_version_id == DeviceTemplateVersion.id, "
        "DeviceEnrollmentToken.template_id == DeviceTemplateVersion.template_id)",
        foreign_keys="[DeviceEnrollmentToken.template_version_id, DeviceEnrollmentToken.template_id]",
        viewonly=True,
        lazy="select",
    )
    enrollments: Mapped[list["DeviceEnrollment"]] = relationship(
        "DeviceEnrollment",
        back_populates="enrollment_token",
        lazy="select",
    )


class DeviceEnrollment(BaseModel):
    __tablename__ = "device_enrollments"

    __table_args__ = (
        UniqueConstraint(
            "gateway_id",
            "external_device_id",
            name="uq_enrollment_gateway_external_id",
        ),
        ForeignKeyConstraint(
            ["template_id", "project_id"],
            ["device_templates.id", "device_templates.project_id"],
            ondelete="RESTRICT",
            name="fk_enrollments_template_project",
        ),
        ForeignKeyConstraint(
            ["template_version_id", "template_id"],
            ["device_template_versions.id", "device_template_versions.template_id"],
            ondelete="RESTRICT",
            name="fk_enrollments_version_template",
        ),
        CheckConstraint(
            "template_version_id IS NULL OR template_id IS NOT NULL",
            name="ck_enrollments_version_requires_template",
        ),
        Index("ix_enrollments_project_status", "project_id", "status"),
        Index("ix_enrollments_gateway_idempotency", "gateway_id", "idempotency_key"),
        Index("ix_enrollments_template_project", "template_id", "project_id"),
        Index("ix_enrollments_template_version", "template_version_id", "template_id"),
    )

    enrollment_token_id: Mapped[str | None] = mapped_column(
        ForeignKey("device_enrollment_tokens.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    gateway_id: Mapped[str] = mapped_column(
        ForeignKey("gateways.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    device_id: Mapped[str | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Persistent device identity independent of IP address.
    external_device_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )

    device_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    model: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    firmware_version: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    connectivity_protocol: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="MQTT",
        server_default="MQTT",
    )

    capabilities_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    template_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        nullable=True,
        index=True,
    )

    # Optional version pin; DB enforces version belongs to template_id.
    template_version_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        nullable=True,
        index=True,
    )

    idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        index=True,
    )

    # PENDING | PROVISIONING | PROVISIONED | ACTIVE | FAILED | SUSPENDED | REVOKED
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="PENDING",
        server_default="PENDING",
        index=True,
    )

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    last_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    source_ip: Mapped[str | None] = mapped_column(
        String(45),
        nullable=True,
    )

    last_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    enrolled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    enrollment_token: Mapped["DeviceEnrollmentToken | None"] = relationship(
        "DeviceEnrollmentToken",
        back_populates="enrollments",
        lazy="select",
    )

    device: Mapped["Device | None"] = relationship(
        "Device",
        lazy="select",
    )

    template: Mapped["DeviceTemplate | None"] = relationship(
        "DeviceTemplate",
        primaryjoin="and_(DeviceEnrollment.template_id == DeviceTemplate.id, "
        "DeviceEnrollment.project_id == DeviceTemplate.project_id)",
        foreign_keys="[DeviceEnrollment.template_id, DeviceEnrollment.project_id]",
        viewonly=True,
        lazy="select",
    )

    template_version: Mapped["DeviceTemplateVersion | None"] = relationship(
        "DeviceTemplateVersion",
        primaryjoin="and_(DeviceEnrollment.template_version_id == DeviceTemplateVersion.id, "
        "DeviceEnrollment.template_id == DeviceTemplateVersion.template_id)",
        foreign_keys="[DeviceEnrollment.template_version_id, DeviceEnrollment.template_id]",
        viewonly=True,
        lazy="select",
    )

    @property
    def capabilities(self) -> list[str]:
        if not self.capabilities_json:
            return []
        try:
            loaded: Any = json.loads(self.capabilities_json)
            if isinstance(loaded, list):
                return [str(item) for item in loaded]
        except Exception:
            pass
        return []
