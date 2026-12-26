from __future__ import annotations

import enum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel

if TYPE_CHECKING:
    from app.modules.organizations.models.organization import Organization
    from app.modules.ota.models.deployment_device import DeploymentDevice
    from app.modules.ota.models.firmware import Firmware
    from app.modules.users.models.user import User


class DeploymentStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    SCHEDULED = "SCHEDULED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class RolloutStrategy(str, enum.Enum):
    IMMEDIATE = "IMMEDIATE"
    BATCHED = "BATCHED"
    CANARY = "CANARY"


class Deployment(BaseModel):
    __tablename__ = "ota_deployments"

    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT', 'SCHEDULED', 'RUNNING', 'PAUSED', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="ck_ota_deployment_status",
        ),
        CheckConstraint(
            "rollout_strategy IN ('IMMEDIATE', 'BATCHED', 'CANARY')",
            name="ck_ota_deployment_strategy",
        ),
        Index("ix_ota_deployments_org_status", "organization_id", "status"),
    )

    organization_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    firmware_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("firmwares.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default=DeploymentStatus.DRAFT.value,
        index=True,
    )
    rollout_strategy: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default=RolloutStrategy.IMMEDIATE.value,
    )
    created_by: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Relationships
    firmware: Mapped["Firmware"] = relationship("Firmware")
    organization: Mapped["Organization"] = relationship("Organization")
    creator: Mapped["User | None"] = relationship("User")
    devices: Mapped[list["DeploymentDevice"]] = relationship(
        "DeploymentDevice",
        back_populates="deployment",
        cascade="all, delete-orphan",
    )
