"""
app/modules/device_templates/repositories/template_repository.py

Data access layer for DeviceTemplate.
All methods flush only; transactions/commits are owned by the service layer.
"""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.access_scope import AccessScope
from app.modules.device_templates.models.device_template import DeviceTemplate
from app.modules.device_templates.models.device_template_version import (
    DeviceTemplateVersion,
)
from app.modules.projects.models.project import Project
from app.modules.tenants.models.tenant import Tenant


def _apply_for_update(stmt, db: Session, enabled: bool):
    if not enabled:
        return stmt
    bind = db.get_bind()
    dialect = bind.dialect.name if bind is not None else ""
    if dialect in {"mysql", "postgresql", "mariadb"}:
        return stmt.with_for_update()
    return stmt


class DeviceTemplateRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, template: DeviceTemplate) -> DeviceTemplate:
        self.db.add(template)
        self.db.flush()
        return template

    def get_by_id(
        self,
        template_id: str,
        *,
        for_update: bool = False,
        include_versions: bool = False,
    ) -> DeviceTemplate | None:
        stmt = select(DeviceTemplate).where(DeviceTemplate.id == template_id)
        if include_versions:
            stmt = stmt.options(selectinload(DeviceTemplate.versions))
        stmt = _apply_for_update(stmt, self.db, for_update)
        return self.db.scalar(stmt)

    def get_by_project_and_code(
        self,
        project_id: str,
        code: str,
        *,
        exclude_id: str | None = None,
    ) -> DeviceTemplate | None:
        stmt = select(DeviceTemplate).where(
            DeviceTemplate.project_id == project_id,
            DeviceTemplate.code == code.strip().upper(),
        )
        if exclude_id:
            stmt = stmt.where(DeviceTemplate.id != exclude_id)
        return self.db.scalar(stmt)

    def exists_by_project_and_code(
        self,
        project_id: str,
        code: str,
        *,
        exclude_id: str | None = None,
    ) -> bool:
        return self.get_by_project_and_code(project_id, code, exclude_id=exclude_id) is not None

    def list_for_scope(
        self,
        scope: AccessScope,
        *,
        project_id: str | None = None,
        search: str | None = None,
        status: str | None = None,
        device_category: str | None = None,
        protocol: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[DeviceTemplate], int]:
        stmt = (
            select(DeviceTemplate)
            .join(Project, DeviceTemplate.project_id == Project.id)
            .join(Tenant, Project.tenant_id == Tenant.id)
        )

        if not scope.is_global:
            stmt = stmt.where(Tenant.organization_id == scope.organization_id)
            if scope.tenant_id:
                stmt = stmt.where(Tenant.id == scope.tenant_id)

        if project_id:
            stmt = stmt.where(DeviceTemplate.project_id == project_id)

        if status:
            stmt = stmt.where(DeviceTemplate.status == status.strip().upper())

        if device_category:
            stmt = stmt.where(DeviceTemplate.device_category == device_category.strip().upper())

        if search and search.strip():
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    DeviceTemplate.code.ilike(pattern),
                    DeviceTemplate.name.ilike(pattern),
                    DeviceTemplate.description.ilike(pattern),
                    DeviceTemplate.manufacturer.ilike(pattern),
                    DeviceTemplate.model.ilike(pattern),
                )
            )

        if protocol:
            proto_upper = protocol.strip().upper()
            proto_exists = (
                select(DeviceTemplateVersion.id)
                .where(
                    DeviceTemplateVersion.template_id == DeviceTemplate.id,
                    DeviceTemplateVersion.connectivity_protocol == proto_upper,
                )
                .exists()
            )
            stmt = stmt.where(proto_exists)

        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = int(self.db.scalar(count_stmt) or 0)

        paged_stmt = (
            stmt.options(selectinload(DeviceTemplate.versions))
            .order_by(DeviceTemplate.updated_at.desc(), DeviceTemplate.code.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list(self.db.scalars(paged_stmt).all())
        return items, total
