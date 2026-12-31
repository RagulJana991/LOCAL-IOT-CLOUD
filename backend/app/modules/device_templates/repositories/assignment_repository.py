"""
app/modules/device_templates/repositories/assignment_repository.py

Data access layer for DeviceTemplateAssignment.
All methods flush only; transactions/commits are owned by the service layer.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.modules.device_templates.constants import ASSIGNMENT_STATUS_ACTIVE
from app.modules.device_templates.models.device_template_assignment import (
    DeviceTemplateAssignment,
)
from app.modules.device_templates.models.device_template_version import (
    DeviceTemplateVersion,
)
from app.modules.device_templates.repositories.template_repository import _apply_for_update


class DeviceTemplateAssignmentRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, assignment: DeviceTemplateAssignment) -> DeviceTemplateAssignment:
        self.db.add(assignment)
        self.db.flush()
        return assignment

    def get_by_id(
        self,
        assignment_id: str,
        *,
        for_update: bool = False,
    ) -> DeviceTemplateAssignment | None:
        stmt = (
            select(DeviceTemplateAssignment)
            .options(
                joinedload(DeviceTemplateAssignment.template_version).joinedload(
                    DeviceTemplateVersion.template
                )
            )
            .where(DeviceTemplateAssignment.id == assignment_id)
        )
        stmt = _apply_for_update(stmt, self.db, for_update)
        return self.db.scalar(stmt)

    def get_active_for_device(
        self,
        device_id: str,
        *,
        for_update: bool = False,
    ) -> DeviceTemplateAssignment | None:
        stmt = (
            select(DeviceTemplateAssignment)
            .options(
                joinedload(DeviceTemplateAssignment.template_version).joinedload(
                    DeviceTemplateVersion.template
                )
            )
            .where(
                DeviceTemplateAssignment.device_id == device_id,
                DeviceTemplateAssignment.status == ASSIGNMENT_STATUS_ACTIVE,
            )
        )
        stmt = _apply_for_update(stmt, self.db, for_update)
        return self.db.scalar(stmt)

    def list_history_for_device(
        self,
        device_id: str,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[DeviceTemplateAssignment], int]:
        count_stmt = (
            select(func.count())
            .select_from(DeviceTemplateAssignment)
            .where(DeviceTemplateAssignment.device_id == device_id)
        )
        total = int(self.db.scalar(count_stmt) or 0)

        stmt = (
            select(DeviceTemplateAssignment)
            .options(
                joinedload(DeviceTemplateAssignment.template_version).joinedload(
                    DeviceTemplateVersion.template
                )
            )
            .where(DeviceTemplateAssignment.device_id == device_id)
            .order_by(
                DeviceTemplateAssignment.assigned_at.desc(),
                DeviceTemplateAssignment.created_at.desc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(self.db.scalars(stmt).all())
        return items, total

    def count_active_for_version(self, template_version_id: str) -> int:
        stmt = (
            select(func.count())
            .select_from(DeviceTemplateAssignment)
            .where(
                DeviceTemplateAssignment.template_version_id == template_version_id,
                DeviceTemplateAssignment.status == ASSIGNMENT_STATUS_ACTIVE,
            )
        )
        return int(self.db.scalar(stmt) or 0)
