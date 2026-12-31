"""
app/modules/device_templates/repositories/sensor_repository.py

Data access layer for DeviceTemplateSensor.
All methods flush only; transactions/commits are owned by the service layer.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.device_templates.models.device_template_sensor import (
    DeviceTemplateSensor,
)
from app.modules.device_templates.repositories.template_repository import _apply_for_update


class DeviceTemplateSensorRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, sensor: DeviceTemplateSensor) -> DeviceTemplateSensor:
        self.db.add(sensor)
        self.db.flush()
        return sensor

    def delete(self, sensor: DeviceTemplateSensor) -> None:
        self.db.delete(sensor)
        self.db.flush()

    def get_by_id(
        self,
        sensor_id: str,
        *,
        for_update: bool = False,
    ) -> DeviceTemplateSensor | None:
        stmt = select(DeviceTemplateSensor).where(DeviceTemplateSensor.id == sensor_id)
        stmt = _apply_for_update(stmt, self.db, for_update)
        return self.db.scalar(stmt)

    def get_by_version_and_code(
        self,
        template_version_id: str,
        code: str,
        *,
        exclude_id: str | None = None,
    ) -> DeviceTemplateSensor | None:
        stmt = select(DeviceTemplateSensor).where(
            DeviceTemplateSensor.template_version_id == template_version_id,
            DeviceTemplateSensor.code == code.strip().upper(),
        )
        if exclude_id:
            stmt = stmt.where(DeviceTemplateSensor.id != exclude_id)
        return self.db.scalar(stmt)

    def exists_by_version_and_code(
        self,
        template_version_id: str,
        code: str,
        *,
        exclude_id: str | None = None,
    ) -> bool:
        return (
            self.get_by_version_and_code(
                template_version_id,
                code,
                exclude_id=exclude_id,
            )
            is not None
        )

    def list_by_version(self, template_version_id: str) -> list[DeviceTemplateSensor]:
        stmt = (
            select(DeviceTemplateSensor)
            .where(DeviceTemplateSensor.template_version_id == template_version_id)
            .order_by(
                DeviceTemplateSensor.display_order.asc(),
                DeviceTemplateSensor.code.asc(),
            )
        )
        return list(self.db.scalars(stmt).all())

    def count_by_version(self, template_version_id: str) -> int:
        stmt = (
            select(func.count())
            .select_from(DeviceTemplateSensor)
            .where(DeviceTemplateSensor.template_version_id == template_version_id)
        )
        return int(self.db.scalar(stmt) or 0)
