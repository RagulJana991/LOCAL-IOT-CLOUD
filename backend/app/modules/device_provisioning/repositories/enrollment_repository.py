"""
app/modules/device_provisioning/repositories/enrollment_repository.py

Data access layer for DeviceEnrollmentToken and DeviceEnrollment.
"""

from __future__ import annotations

from sqlalchemy import and_, select, update
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope
from app.modules.device_provisioning.models.device_enrollment import (
    DeviceEnrollment,
    DeviceEnrollmentToken,
)
from app.modules.projects.models.project import Project
from app.modules.tenants.models.tenant import Tenant


class EnrollmentRepository:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------
    # Tokens
    # ------------------------------------------------------------------

    def create_token(self, token: DeviceEnrollmentToken) -> DeviceEnrollmentToken:
        self.db.add(token)
        self.db.commit()
        self.db.refresh(token)
        return token

    def get_token_by_token_id(self, token_id: str) -> DeviceEnrollmentToken | None:
        stmt = select(DeviceEnrollmentToken).where(
            DeviceEnrollmentToken.token_id == token_id
        )
        return self.db.scalar(stmt)

    def get_token_for_scope(
        self,
        record_id: str,
        scope: AccessScope,
    ) -> DeviceEnrollmentToken | None:
        stmt = (
            select(DeviceEnrollmentToken)
            .join(Project, DeviceEnrollmentToken.project_id == Project.id)
            .join(Tenant, Project.tenant_id == Tenant.id)
            .where(DeviceEnrollmentToken.id == record_id)
        )
        if not scope.is_global:
            stmt = stmt.where(Tenant.organization_id == scope.organization_id)
            if scope.tenant_id:
                stmt = stmt.where(Tenant.id == scope.tenant_id)
        return self.db.scalar(stmt)

    def list_tokens_for_scope(
        self,
        scope: AccessScope,
        *,
        project_id: str | None = None,
        gateway_id: str | None = None,
        include_revoked: bool = True,
    ) -> list[DeviceEnrollmentToken]:
        stmt = (
            select(DeviceEnrollmentToken)
            .join(Project, DeviceEnrollmentToken.project_id == Project.id)
            .join(Tenant, Project.tenant_id == Tenant.id)
        )
        if not scope.is_global:
            stmt = stmt.where(Tenant.organization_id == scope.organization_id)
            if scope.tenant_id:
                stmt = stmt.where(Tenant.id == scope.tenant_id)
        if project_id:
            stmt = stmt.where(DeviceEnrollmentToken.project_id == project_id)
        if gateway_id:
            stmt = stmt.where(DeviceEnrollmentToken.gateway_id == gateway_id)
        if not include_revoked:
            stmt = stmt.where(
                DeviceEnrollmentToken.revoked_at.is_(None),
                DeviceEnrollmentToken.is_active == True,  # noqa: E712
            )
        stmt = stmt.order_by(DeviceEnrollmentToken.created_at.desc())
        return list(self.db.scalars(stmt).all())

    def try_consume_token_use(self, token_record_id: str) -> bool:
        """
        Atomically increment used_count iff the token is active, unrevoked,
        and below max_uses. Returns True if a use slot was acquired.
        """
        stmt = (
            update(DeviceEnrollmentToken)
            .where(
                and_(
                    DeviceEnrollmentToken.id == token_record_id,
                    DeviceEnrollmentToken.is_active == True,  # noqa: E712
                    DeviceEnrollmentToken.revoked_at.is_(None),
                    DeviceEnrollmentToken.used_count < DeviceEnrollmentToken.max_uses,
                )
            )
            .values(used_count=DeviceEnrollmentToken.used_count + 1)
        )
        result = self.db.execute(stmt)
        return (result.rowcount or 0) == 1

    # ------------------------------------------------------------------
    # Enrollments
    # ------------------------------------------------------------------

    def get_enrollment_by_gateway_external_id(
        self,
        gateway_id: str,
        external_device_id: str,
    ) -> DeviceEnrollment | None:
        stmt = select(DeviceEnrollment).where(
            and_(
                DeviceEnrollment.gateway_id == gateway_id,
                DeviceEnrollment.external_device_id == external_device_id,
            )
        )
        return self.db.scalar(stmt)

    def get_enrollment_by_idempotency_key(
        self,
        gateway_id: str,
        idempotency_key: str,
    ) -> DeviceEnrollment | None:
        stmt = select(DeviceEnrollment).where(
            and_(
                DeviceEnrollment.gateway_id == gateway_id,
                DeviceEnrollment.idempotency_key == idempotency_key,
            )
        )
        return self.db.scalar(stmt)

    def list_enrollments_for_scope(
        self,
        scope: AccessScope,
        *,
        project_id: str | None = None,
        gateway_id: str | None = None,
        status: str | None = None,
    ) -> list[DeviceEnrollment]:
        stmt = (
            select(DeviceEnrollment)
            .join(Project, DeviceEnrollment.project_id == Project.id)
            .join(Tenant, Project.tenant_id == Tenant.id)
        )
        if not scope.is_global:
            stmt = stmt.where(Tenant.organization_id == scope.organization_id)
            if scope.tenant_id:
                stmt = stmt.where(Tenant.id == scope.tenant_id)
        if project_id:
            stmt = stmt.where(DeviceEnrollment.project_id == project_id)
        if gateway_id:
            stmt = stmt.where(DeviceEnrollment.gateway_id == gateway_id)
        if status:
            stmt = stmt.where(DeviceEnrollment.status == status.upper())
        stmt = stmt.order_by(DeviceEnrollment.created_at.desc())
        return list(self.db.scalars(stmt).all())
