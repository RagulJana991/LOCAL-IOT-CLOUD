"""
app/modules/device_templates/repositories/snapshot_repository.py

Data access layer for DeviceTemplateSnapshot (Phase 5A.3.2-F).
All methods flush only; transactions/commits are owned by the service layer.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.modules.device_templates.constants import SNAPSHOT_TYPE_PRE_UPGRADE
from app.modules.device_templates.models.device_template_snapshot import (
    DeviceTemplateSnapshot,
)
from app.modules.device_templates.models.device_template_version import (
    DeviceTemplateVersion,
)
from app.modules.device_templates.repositories.template_repository import _apply_for_update


class DeviceTemplateSnapshotRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, snapshot: DeviceTemplateSnapshot) -> DeviceTemplateSnapshot:
        self.db.add(snapshot)
        self.db.flush()
        return snapshot

    def get_by_id_for_device(
        self,
        snapshot_id: str,
        device_id: str,
        *,
        for_update: bool = False,
    ) -> DeviceTemplateSnapshot | None:
        stmt = (
            select(DeviceTemplateSnapshot)
            .options(
                joinedload(DeviceTemplateSnapshot.template_version).joinedload(
                    DeviceTemplateVersion.template
                ),
                joinedload(DeviceTemplateSnapshot.target_template_version).joinedload(
                    DeviceTemplateVersion.template
                ),
                joinedload(DeviceTemplateSnapshot.creator),
                joinedload(DeviceTemplateSnapshot.restorer),
            )
            .where(
                DeviceTemplateSnapshot.id == snapshot_id,
                DeviceTemplateSnapshot.device_id == device_id,
            )
        )
        stmt = _apply_for_update(stmt, self.db, for_update)
        return self.db.scalar(stmt)

    def get_latest_for_device(
        self,
        device_id: str,
        *,
        snapshot_type: str | None = SNAPSHOT_TYPE_PRE_UPGRADE,
        for_update: bool = False,
    ) -> DeviceTemplateSnapshot | None:
        stmt = (
            select(DeviceTemplateSnapshot)
            .options(
                joinedload(DeviceTemplateSnapshot.template_version).joinedload(
                    DeviceTemplateVersion.template
                ),
                joinedload(DeviceTemplateSnapshot.target_template_version).joinedload(
                    DeviceTemplateVersion.template
                ),
                joinedload(DeviceTemplateSnapshot.creator),
                joinedload(DeviceTemplateSnapshot.restorer),
            )
            .where(DeviceTemplateSnapshot.device_id == device_id)
        )
        if snapshot_type:
            stmt = stmt.where(DeviceTemplateSnapshot.snapshot_type == snapshot_type)
        stmt = stmt.order_by(
            DeviceTemplateSnapshot.created_at.desc(),
            DeviceTemplateSnapshot.id.desc(),
        ).limit(1)
        stmt = _apply_for_update(stmt, self.db, for_update)
        return self.db.scalar(stmt)

    def list_for_device(
        self,
        device_id: str,
        *,
        page: int = 1,
        page_size: int = 20,
        snapshot_type: str | None = None,
    ) -> tuple[list[DeviceTemplateSnapshot], int]:
        count_stmt = (
            select(func.count())
            .select_from(DeviceTemplateSnapshot)
            .where(DeviceTemplateSnapshot.device_id == device_id)
        )
        if snapshot_type:
            count_stmt = count_stmt.where(
                DeviceTemplateSnapshot.snapshot_type == snapshot_type.strip().upper()
            )
        total = int(self.db.scalar(count_stmt) or 0)

        stmt = (
            select(DeviceTemplateSnapshot)
            .options(
                joinedload(DeviceTemplateSnapshot.template_version).joinedload(
                    DeviceTemplateVersion.template
                ),
                joinedload(DeviceTemplateSnapshot.target_template_version).joinedload(
                    DeviceTemplateVersion.template
                ),
                joinedload(DeviceTemplateSnapshot.creator),
                joinedload(DeviceTemplateSnapshot.restorer),
            )
            .where(DeviceTemplateSnapshot.device_id == device_id)
        )
        if snapshot_type:
            stmt = stmt.where(
                DeviceTemplateSnapshot.snapshot_type == snapshot_type.strip().upper()
            )
        stmt = (
            stmt.order_by(
                DeviceTemplateSnapshot.created_at.desc(),
                DeviceTemplateSnapshot.id.desc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(self.db.scalars(stmt).all())
        return items, total

    def count_for_device(self, device_id: str, *, snapshot_type: str | None = None) -> int:
        stmt = (
            select(func.count())
            .select_from(DeviceTemplateSnapshot)
            .where(DeviceTemplateSnapshot.device_id == device_id)
        )
        if snapshot_type:
            stmt = stmt.where(DeviceTemplateSnapshot.snapshot_type == snapshot_type)
        return int(self.db.scalar(stmt) or 0)
