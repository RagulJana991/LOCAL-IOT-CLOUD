from __future__ import annotations

import enum
from typing import TYPE_CHECKING

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import BaseModel

if TYPE_CHECKING:
    from app.modules.devices.models.device import Device
    from app.modules.ota.models.deployment import Deployment


class DeploymentDeviceStatus(str, enum.Enum):
    PENDING = "PENDING"
    DOWNLOADING = "DOWNLOADING"
    INSTALLING = "INSTALLING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class DeploymentDevice(BaseModel):
    __tablename__ = "ota_deployment_devices"

    __table_args__ = (
        UniqueConstraint(
            "deployment_id",
            "device_id",
            name="uq_ota_deployment_device",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'DOWNLOADING', 'INSTALLING', 'SUCCEEDED', 'FAILED', 'CANCELLED')",
            name="ck_ota_deployment_device_status",
        ),
        CheckConstraint(
            "progress_percent >= 0 AND progress_percent <= 100",
            name="ck_ota_deployment_device_progress",
        ),
        Index(
            "ix_ota_deployment_device_status",
            "deployment_id",
            "status",
        ),
    )

    deployment_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("ota_deployments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    device_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("devices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DeploymentDeviceStatus.PENDING.value,
        index=True,
    )
    progress_percent: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    failure_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    deployment: Mapped["Deployment"] = relationship(
        "Deployment",
        back_populates="devices",
    )
    device: Mapped["Device"] = relationship("Device")
