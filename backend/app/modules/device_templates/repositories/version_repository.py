"""
app/modules/device_templates/repositories/version_repository.py

Data access layer for DeviceTemplateVersion.
All methods flush only; transactions/commits are owned by the service layer.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.modules.device_templates.constants import TEMPLATE_VERSION_STATUS_PUBLISHED
from app.modules.device_templates.models.device_template_version import (
    DeviceTemplateVersion,
)
from app.modules.device_templates.repositories.template_repository import _apply_for_update


class DeviceTemplateVersionRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, version: DeviceTemplateVersion) -> DeviceTemplateVersion:
        self.db.add(version)
        self.db.flush()
        return version

    def get_by_id(
        self,
        version_id: str,
        *,
        for_update: bool = False,
        include_sensors: bool = False,
    ) -> DeviceTemplateVersion | None:
        stmt = select(DeviceTemplateVersion).where(DeviceTemplateVersion.id == version_id)
        if include_sensors:
            stmt = stmt.options(selectinload(DeviceTemplateVersion.sensors))
        stmt = _apply_for_update(stmt, self.db, for_update)
        return self.db.scalar(stmt)

    def get_by_template_and_number(
        self,
        template_id: str,
        version_number: int,
    ) -> DeviceTemplateVersion | None:
        stmt = select(DeviceTemplateVersion).where(
            DeviceTemplateVersion.template_id == template_id,
            DeviceTemplateVersion.version_number == version_number,
        )
        return self.db.scalar(stmt)

    def get_by_template_and_label(
        self,
        template_id: str,
        version_label: str,
        *,
        exclude_id: str | None = None,
    ) -> DeviceTemplateVersion | None:
        stmt = select(DeviceTemplateVersion).where(
            DeviceTemplateVersion.template_id == template_id,
            DeviceTemplateVersion.version_label == version_label.strip(),
        )
        if exclude_id:
            stmt = stmt.where(DeviceTemplateVersion.id != exclude_id)
        return self.db.scalar(stmt)

    def get_next_version_number(self, template_id: str) -> int:
        stmt = select(func.max(DeviceTemplateVersion.version_number)).where(
            DeviceTemplateVersion.template_id == template_id
        )
        current_max = self.db.scalar(stmt)
        return int(current_max or 0) + 1

    def get_latest_for_template(
        self,
        template_id: str,
        *,
        include_sensors: bool = False,
    ) -> DeviceTemplateVersion | None:
        stmt = (
            select(DeviceTemplateVersion)
            .where(DeviceTemplateVersion.template_id == template_id)
            .order_by(DeviceTemplateVersion.version_number.desc())
            .limit(1)
        )
        if include_sensors:
            stmt = stmt.options(selectinload(DeviceTemplateVersion.sensors))
        return self.db.scalar(stmt)

    def get_latest_published_for_template(
        self,
        template_id: str,
    ) -> DeviceTemplateVersion | None:
        stmt = (
            select(DeviceTemplateVersion)
            .where(
                DeviceTemplateVersion.template_id == template_id,
                DeviceTemplateVersion.status == TEMPLATE_VERSION_STATUS_PUBLISHED,
            )
            .order_by(DeviceTemplateVersion.version_number.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def list_by_template(
        self,
        template_id: str,
        *,
        status: str | None = None,
        include_sensors: bool = False,
    ) -> list[DeviceTemplateVersion]:
        stmt = select(DeviceTemplateVersion).where(
            DeviceTemplateVersion.template_id == template_id
        )
        if status:
            stmt = stmt.where(DeviceTemplateVersion.status == status.strip().upper())
        if include_sensors:
            stmt = stmt.options(selectinload(DeviceTemplateVersion.sensors))
        stmt = stmt.order_by(DeviceTemplateVersion.version_number.desc())
        return list(self.db.scalars(stmt).all())

    def count_by_template(self, template_id: str) -> int:
        stmt = (
            select(func.count())
            .select_from(DeviceTemplateVersion)
            .where(DeviceTemplateVersion.template_id == template_id)
        )
        return int(self.db.scalar(stmt) or 0)
