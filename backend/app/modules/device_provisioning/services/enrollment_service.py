"""
app/modules/device_provisioning/services/enrollment_service.py

Business logic for Phase 5A.3.1 device identity & secure enrollment:
  - Create, list, and revoke scoped enrollment tokens (Admin JWT).
  - Authenticate & register new devices via Authorization Bearer enrollment token.
  - Enforce expiration, revocation, usage limits, tenant/gateway scope, and idempotency.
  - Never store or log plaintext enrollment tokens or secrets.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import re

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope
from app.core.permissions import Role
from app.core.tenant_guard import TenantGuard
from app.modules.administration.models.audit_log import AuditLog
from app.modules.device_provisioning.models.device_enrollment import (
    DeviceEnrollment,
    DeviceEnrollmentToken,
)
from app.modules.device_provisioning.repositories.enrollment_repository import (
    EnrollmentRepository,
)
from app.modules.device_provisioning.schemas.enrollment import (
    DeviceEnrollmentRecordResponse,
    EnrollmentRegisterRequest,
    EnrollmentRegisterResponse,
    EnrollmentTokenCreate,
    EnrollmentTokenCreated,
    EnrollmentTokenResponse,
)
from app.modules.device_provisioning.security.enrollment_tokens import (
    build_enrollment_token,
    generate_enrollment_secret,
    generate_enrollment_token_id,
    hash_enrollment_secret,
    parse_enrollment_token,
    verify_enrollment_secret,
)
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_capability import DeviceCapability
from app.modules.gateways.models.gateway import Gateway
from app.modules.licensing.features import LicenseFeature
from app.modules.licensing.services.license_policy import license_policy
from app.modules.licensing.services.license_usage import license_usage
from app.modules.projects.models.project import Project
from app.modules.tenants.models.tenant import Tenant

logger = logging.getLogger(__name__)

_INDUSTRIAL_PROTOCOLS = {"MODBUS_TCP", "MODBUS_RTU", "OPC_UA"}
_CODE_SANITIZE_RE = re.compile(r"[^A-Za-z0-9_-]+")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_token_status(token: DeviceEnrollmentToken, now: datetime | None = None) -> str:
    ref_now = now or _utcnow()
    if token.revoked_at is not None or not token.is_active:
        return "REVOKED"
    expires = _as_utc(token.expires_at)
    if expires is not None and expires <= ref_now:
        return "EXPIRED"
    if token.used_count >= token.max_uses:
        return "EXHAUSTED"
    return "ACTIVE"


def _token_to_response(token: DeviceEnrollmentToken, now: datetime | None = None) -> EnrollmentTokenResponse:
    return EnrollmentTokenResponse(
        id=token.id,
        token_id=token.token_id,
        name=token.name,
        project_id=token.project_id,
        gateway_id=token.gateway_id,
        template_id=token.template_id,
        expires_at=token.expires_at,
        max_uses=token.max_uses,
        used_count=token.used_count,
        revoked_at=token.revoked_at,
        created_by=token.created_by,
        is_active=bool(token.is_active),
        status=_compute_token_status(token, now),
        created_at=token.created_at,
        updated_at=token.updated_at,
    )


def _enrollment_to_record_response(record: DeviceEnrollment) -> DeviceEnrollmentRecordResponse:
    return DeviceEnrollmentRecordResponse(
        id=record.id,
        enrollment_token_id=record.enrollment_token_id,
        project_id=record.project_id,
        gateway_id=record.gateway_id,
        device_id=record.device_id,
        external_device_id=record.external_device_id,
        device_name=record.device_name,
        model=record.model,
        firmware_version=record.firmware_version,
        connectivity_protocol=record.connectivity_protocol,
        capabilities=record.capabilities,
        template_id=record.template_id,
        status=record.status,
        attempt_count=record.attempt_count,
        last_error=record.last_error,
        source_ip=record.source_ip,
        last_attempt_at=record.last_attempt_at,
        enrolled_at=record.enrolled_at,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def require_enrollment_admin(scope: AccessScope) -> None:
    if scope.role not in {Role.SUPER_ADMIN.value, Role.ORG_ADMIN.value}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to manage device enrollment tokens.",
        )


def _write_audit_event(
    db: Session,
    *,
    action: str,
    status_str: str,
    resource_type: str,
    resource_id: str | None = None,
    user_id: str | None = None,
    user_name: str | None = None,
    ip_address: str | None = None,
    details: dict | None = None,
    commit: bool = False,
) -> None:
    try:
        db.add(
            AuditLog(
                user_id=user_id,
                user_name=user_name,
                action=action,
                module="Enrollment",
                resource_type=resource_type,
                resource_id=resource_id,
                status=status_str,
                details=details or {},
                ip_address=ip_address,
            )
        )
        if commit:
            db.commit()
    except Exception as exc:
        logger.warning("Could not write enrollment audit event '%s': %s", action, exc)
        if commit:
            try:
                db.rollback()
            except Exception:
                pass


def _derive_unique_device_code(db: Session, gateway_id: str, external_device_id: str) -> str:
    """
    Derive a unique Device.code (max 20 chars) scoped to gateway_id from external_device_id.
    Uses external_device_id directly when it fits and is free; otherwise hashes deterministically.
    """
    cleaned = _CODE_SANITIZE_RE.sub("-", external_device_id.strip()).strip("-_").upper()
    if len(cleaned) < 2:
        cleaned = "DEV"

    if len(cleaned) <= 20:
        existing = db.scalar(
            select(Device.id).where(Device.gateway_id == gateway_id, Device.code == cleaned)
        )
        if not existing:
            return cleaned

    digest = hashlib.sha256(external_device_id.encode("utf-8")).hexdigest().upper()
    for attempt in range(0, 10):
        salt_input = external_device_id if attempt == 0 else f"{external_device_id}:{attempt}"
        suffix = hashlib.sha256(salt_input.encode("utf-8")).hexdigest()[:6].upper()
        candidate = f"{cleaned[:13].rstrip('-_')}-{suffix}"
        if len(candidate) < 2:
            candidate = f"D-{digest[:6]}"
        existing = db.scalar(
            select(Device.id).where(Device.gateway_id == gateway_id, Device.code == candidate)
        )
        if not existing:
            return candidate

    return f"EN-{digest[:17]}"


class EnrollmentService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = EnrollmentRepository(db)

    # ------------------------------------------------------------------
    # Admin: Create Token
    # ------------------------------------------------------------------

    def create_token(
        self,
        payload: EnrollmentTokenCreate,
        scope: AccessScope,
        *,
        created_by: str | None = None,
        created_by_name: str | None = None,
        ip_address: str | None = None,
    ) -> EnrollmentTokenCreated:
        require_enrollment_admin(scope)

        # Verify caller has access to both project and gateway within their org/tenant scope.
        project = TenantGuard.project(self.db, payload.project_id, scope)
        gateway = TenantGuard.gateway(self.db, payload.gateway_id, scope)

        if gateway.project_id != project.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Gateway does not belong to the specified project.",
            )

        if payload.template_id is not None:
            from app.modules.device_templates.constants import TEMPLATE_STATUS_ARCHIVED

            tpl = TenantGuard.device_template(self.db, payload.template_id, scope)
            if tpl.project_id != project.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Template does not belong to the specified project.",
                )
            if tpl.status == TEMPLATE_STATUS_ARCHIVED:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot bind enrollment token to an archived device template.",
                )

        now = _utcnow()
        if payload.expires_at is not None:
            expires_at = _as_utc(payload.expires_at)
            assert expires_at is not None
            if expires_at <= now:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Token expiration time must be in the future.",
                )
        elif payload.expires_in_hours is not None:
            expires_at = now + timedelta(hours=payload.expires_in_hours)
        else:
            expires_at = now + timedelta(hours=24)

        token_id = generate_enrollment_token_id()
        secret = generate_enrollment_secret()
        token_hash = hash_enrollment_secret(secret)

        token_record = DeviceEnrollmentToken(
            token_id=token_id,
            token_hash=token_hash,
            name=payload.name.strip(),
            project_id=project.id,
            gateway_id=gateway.id,
            template_id=payload.template_id,
            expires_at=expires_at,
            max_uses=payload.max_uses,
            used_count=0,
            created_by=created_by,
            is_active=True,
        )
        self.db.add(token_record)
        self.db.flush()

        _write_audit_event(
            self.db,
            action="ENROLLMENT_TOKEN_CREATED",
            status_str="Success",
            resource_type="device_enrollment_token",
            resource_id=token_record.id,
            user_id=created_by,
            user_name=created_by_name,
            ip_address=ip_address,
            details={
                "token_id": token_id,
                "name": token_record.name,
                "project_id": project.id,
                "gateway_id": gateway.id,
                "template_id": payload.template_id,
                "max_uses": payload.max_uses,
                "expires_at": expires_at.isoformat(),
            },
        )
        self.db.commit()
        self.db.refresh(token_record)

        raw_token = build_enrollment_token(token_id, secret)
        base = _token_to_response(token_record, now)
        return EnrollmentTokenCreated(
            **base.model_dump(),
            enrollment_token=raw_token,
        )

    # ------------------------------------------------------------------
    # Admin: List Tokens
    # ------------------------------------------------------------------

    def list_tokens(
        self,
        scope: AccessScope,
        *,
        project_id: str | None = None,
        gateway_id: str | None = None,
        include_revoked: bool = True,
        include_expired: bool = True,
    ) -> list[EnrollmentTokenResponse]:
        require_enrollment_admin(scope)

        if project_id:
            TenantGuard.project(self.db, project_id, scope)
        if gateway_id:
            TenantGuard.gateway(self.db, gateway_id, scope)

        now = _utcnow()
        records = self.repo.list_tokens_for_scope(
            scope,
            project_id=project_id,
            gateway_id=gateway_id,
            include_revoked=include_revoked,
        )
        results: list[EnrollmentTokenResponse] = []
        for rec in records:
            resp = _token_to_response(rec, now)
            if not include_expired and resp.status == "EXPIRED":
                continue
            results.append(resp)
        return results

    # ------------------------------------------------------------------
    # Admin: Revoke Token
    # ------------------------------------------------------------------

    def revoke_token(
        self,
        token_record_id: str,
        scope: AccessScope,
        *,
        revoked_by: str | None = None,
        revoked_by_name: str | None = None,
        ip_address: str | None = None,
    ) -> None:
        require_enrollment_admin(scope)

        token_record = self.repo.get_token_for_scope(token_record_id, scope)
        if token_record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Enrollment token not found.",
            )

        if token_record.revoked_at is None or token_record.is_active:
            token_record.is_active = False
            token_record.revoked_at = _utcnow()
            _write_audit_event(
                self.db,
                action="ENROLLMENT_TOKEN_REVOKED",
                status_str="Success",
                resource_type="device_enrollment_token",
                resource_id=token_record.id,
                user_id=revoked_by,
                user_name=revoked_by_name,
                ip_address=ip_address,
                details={
                    "token_id": token_record.token_id,
                    "project_id": token_record.project_id,
                    "gateway_id": token_record.gateway_id,
                },
            )
            self.db.commit()

    # ------------------------------------------------------------------
    # Admin: List Enrollments
    # ------------------------------------------------------------------

    def list_enrollments(
        self,
        scope: AccessScope,
        *,
        project_id: str | None = None,
        gateway_id: str | None = None,
        status_filter: str | None = None,
    ) -> list[DeviceEnrollmentRecordResponse]:
        require_enrollment_admin(scope)

        if project_id:
            TenantGuard.project(self.db, project_id, scope)
        if gateway_id:
            TenantGuard.gateway(self.db, gateway_id, scope)

        records = self.repo.list_enrollments_for_scope(
            scope,
            project_id=project_id,
            gateway_id=gateway_id,
            status=status_filter,
        )
        return [_enrollment_to_record_response(r) for r in records]

    # ------------------------------------------------------------------
    # Device: Authenticate Enrollment Token & Register
    # ------------------------------------------------------------------

    def _authenticate_token(
        self,
        raw_token: str,
        *,
        source_ip: str | None,
        external_device_id: str | None = None,
    ) -> DeviceEnrollmentToken:
        auth_headers = {"WWW-Authenticate": "Bearer"}

        try:
            token_id, secret = parse_enrollment_token(raw_token)
        except ValueError:
            _write_audit_event(
                self.db,
                action="DEVICE_ENROLLMENT_DENIED",
                status_str="Failed",
                resource_type="device_enrollment_token",
                ip_address=source_ip,
                details={
                    "reason": "malformed_token",
                    "external_device_id": external_device_id,
                },
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid enrollment token.",
                headers=auth_headers,
            )

        token_record = self.repo.get_token_by_token_id(token_id)
        if token_record is None or not verify_enrollment_secret(secret, token_record.token_hash):
            _write_audit_event(
                self.db,
                action="DEVICE_ENROLLMENT_DENIED",
                status_str="Failed",
                resource_type="device_enrollment_token",
                resource_id=token_record.id if token_record else None,
                ip_address=source_ip,
                details={
                    "reason": "invalid_or_unknown_token",
                    "token_id": token_id,
                    "external_device_id": external_device_id,
                },
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid enrollment token.",
                headers=auth_headers,
            )

        if token_record.revoked_at is not None or not token_record.is_active:
            _write_audit_event(
                self.db,
                action="DEVICE_ENROLLMENT_DENIED",
                status_str="Failed",
                resource_type="device_enrollment_token",
                resource_id=token_record.id,
                ip_address=source_ip,
                details={
                    "reason": "token_revoked",
                    "token_id": token_id,
                    "external_device_id": external_device_id,
                },
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Enrollment token has been revoked.",
                headers=auth_headers,
            )

        now = _utcnow()
        expires_at = _as_utc(token_record.expires_at)
        if expires_at is None or expires_at <= now:
            _write_audit_event(
                self.db,
                action="DEVICE_ENROLLMENT_DENIED",
                status_str="Failed",
                resource_type="device_enrollment_token",
                resource_id=token_record.id,
                ip_address=source_ip,
                details={
                    "reason": "token_expired",
                    "token_id": token_id,
                    "external_device_id": external_device_id,
                },
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Enrollment token has expired.",
                headers=auth_headers,
            )

        return token_record

    def _build_replay_response(
        self,
        enrollment: DeviceEnrollment,
        device: Device,
        *,
        token_record: DeviceEnrollmentToken,
        source_ip: str | None,
    ) -> EnrollmentRegisterResponse:
        enrollment.attempt_count += 1
        enrollment.last_attempt_at = _utcnow()
        if source_ip:
            enrollment.source_ip = source_ip

        _write_audit_event(
            self.db,
            action="DEVICE_ENROLLMENT_REPLAY",
            status_str="Success",
            resource_type="device_enrollment",
            resource_id=enrollment.id,
            ip_address=source_ip,
            details={
                "token_id": token_record.token_id,
                "device_id": device.id,
                "external_device_id": enrollment.external_device_id,
                "project_id": enrollment.project_id,
                "gateway_id": enrollment.gateway_id,
                "attempt_count": enrollment.attempt_count,
            },
        )
        self.db.commit()
        self.db.refresh(enrollment)

        return EnrollmentRegisterResponse(
            enrollment_id=enrollment.id,
            device_id=device.id,
            device_code=device.code,
            external_device_id=enrollment.external_device_id,
            device_name=device.name,
            project_id=enrollment.project_id,
            gateway_id=enrollment.gateway_id,
            template_id=enrollment.template_id,
            connectivity_protocol=device.connectivity_protocol,
            capabilities=enrollment.capabilities,
            status=enrollment.status,
            idempotent_replay=True,
            enrolled_at=enrollment.enrolled_at,
            message="Device is already enrolled; returning existing registration without creating a duplicate or exposing credentials.",
        )

    def register_device(
        self,
        raw_token: str,
        payload: EnrollmentRegisterRequest,
        *,
        idempotency_key: str | None = None,
        source_ip: str | None = None,
    ) -> tuple[EnrollmentRegisterResponse, bool]:
        """
        Register a device using a valid enrollment token.

        Returns `(response, created)` where `created=True` for a newly registered device (HTTP 201)
        and `created=False` for an idempotent replay (HTTP 200).
        """
        token_record = self._authenticate_token(
            raw_token,
            source_ip=source_ip,
            external_device_id=payload.external_device_id,
        )

        # Verify authorized hierarchy still exists, is active, and matches assertions.
        gateway = self.db.get(Gateway, token_record.gateway_id)
        project = self.db.get(Project, token_record.project_id)
        tenant = self.db.get(Tenant, project.tenant_id) if project else None

        if (
            not gateway
            or not project
            or not tenant
            or not gateway.is_active
            or not project.is_active
            or not tenant.is_active
            or gateway.project_id != project.id
        ):
            _write_audit_event(
                self.db,
                action="DEVICE_ENROLLMENT_DENIED",
                status_str="Failed",
                resource_type="device_enrollment_token",
                resource_id=token_record.id,
                ip_address=source_ip,
                details={
                    "reason": "inactive_or_invalid_hierarchy",
                    "token_id": token_record.token_id,
                    "external_device_id": payload.external_device_id,
                },
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Authorized project, tenant, or gateway is inactive or misconfigured.",
            )

        # Enforce explicit scope assertions if the client provided tenant/project/gateway IDs.
        if (
            (payload.tenant_id is not None and payload.tenant_id != tenant.id)
            or (payload.project_id is not None and payload.project_id != project.id)
            or (payload.gateway_id is not None and payload.gateway_id != gateway.id)
        ):
            _write_audit_event(
                self.db,
                action="DEVICE_ENROLLMENT_DENIED",
                status_str="Failed",
                resource_type="device_enrollment_token",
                resource_id=token_record.id,
                ip_address=source_ip,
                details={
                    "reason": "scope_mismatch",
                    "token_id": token_record.token_id,
                    "external_device_id": payload.external_device_id,
                    "authorized_project_id": project.id,
                    "authorized_gateway_id": gateway.id,
                    "requested_tenant_id": payload.tenant_id,
                    "requested_project_id": payload.project_id,
                    "requested_gateway_id": payload.gateway_id,
                },
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Device cannot enroll outside its authorized tenant, project, or gateway.",
            )

        now = _utcnow()

        # Idempotency check BEFORE consuming a token usage slot so retries of a completed
        # enrollment succeed cleanly even when max_uses == 1.
        existing_enrollment = self.repo.get_enrollment_by_gateway_external_id(
            gateway.id,
            payload.external_device_id,
        )
        if existing_enrollment is None and idempotency_key:
            existing_enrollment = self.repo.get_enrollment_by_idempotency_key(
                gateway.id,
                idempotency_key,
            )

        if existing_enrollment is not None and existing_enrollment.device_id:
            if existing_enrollment.external_device_id != payload.external_device_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency-Key was already used for a different device identity.",
                )
            existing_device = self.db.get(Device, existing_enrollment.device_id)
            if existing_device is not None:
                return (
                    self._build_replay_response(
                        existing_enrollment,
                        existing_device,
                        token_record=token_record,
                        source_ip=source_ip,
                    ),
                    False,
                )

        # Check if a device already carries this external_device_id on the gateway.
        existing_device = self.db.scalar(
            select(Device).where(
                Device.gateway_id == gateway.id,
                Device.external_device_id == payload.external_device_id,
            )
        )
        if existing_device is not None:
            enrollment = existing_enrollment or DeviceEnrollment(
                enrollment_token_id=token_record.id,
                project_id=project.id,
                gateway_id=gateway.id,
                device_id=existing_device.id,
                external_device_id=payload.external_device_id,
                device_name=existing_device.name,
                model=existing_device.model,
                firmware_version=existing_device.firmware_version,
                connectivity_protocol=existing_device.connectivity_protocol,
                capabilities_json=json.dumps(payload.capabilities),
                template_id=token_record.template_id,
                idempotency_key=idempotency_key,
                status=existing_device.enrollment_status or "PENDING",
                attempt_count=0,
                source_ip=source_ip,
                last_attempt_at=now,
                enrolled_at=now,
            )
            if existing_enrollment is None:
                self.db.add(enrollment)
                self.db.flush()
            return (
                self._build_replay_response(
                    enrollment,
                    existing_device,
                    token_record=token_record,
                    source_ip=source_ip,
                ),
                False,
            )

        # Enforce license device capacity before consuming a token slot.
        if token_record.template_id is not None:
            from app.modules.device_templates.constants import TEMPLATE_STATUS_ARCHIVED
            from app.modules.device_templates.models.device_template import DeviceTemplate

            bound_template = self.db.get(DeviceTemplate, token_record.template_id)
            if bound_template is not None and bound_template.status == TEMPLATE_STATUS_ARCHIVED:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot create a new enrollment binding to an archived device template.",
                )

        snapshot = license_policy.get_snapshot(self.db)
        current_count = license_usage.count_devices(self.db)
        license_policy.ensure_capacity(
            snapshot,
            LicenseFeature.DEVICES,
            current_count=current_count,
        )

        # Atomically claim one usage slot on the token.
        consumed = self.repo.try_consume_token_use(token_record.id)
        if not consumed:
            self.db.rollback()
            _write_audit_event(
                self.db,
                action="DEVICE_ENROLLMENT_DENIED",
                status_str="Failed",
                resource_type="device_enrollment_token",
                resource_id=token_record.id,
                ip_address=source_ip,
                details={
                    "reason": "token_exhausted",
                    "token_id": token_record.token_id,
                    "external_device_id": payload.external_device_id,
                },
                commit=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Enrollment token usage limit exceeded.",
            )

        # Create Device + Capabilities + DeviceEnrollment atomically in one transaction.
        protocol = payload.connectivity_protocol.upper()
        is_industrial = protocol in _INDUSTRIAL_PROTOCOLS
        device_code = _derive_unique_device_code(
            self.db,
            gateway.id,
            payload.external_device_id,
        )

        device = Device(
            gateway_id=gateway.id,
            code=device_code,
            external_device_id=payload.external_device_id,
            name=payload.device_name,
            model=payload.model,
            firmware_version=payload.firmware_version,
            connectivity_protocol=protocol,
            gateway_transport_protocol=gateway.protocol if is_industrial else None,
            communication_mode="POLLING" if is_industrial else "PUSH",
            device_category="INDUSTRIAL" if is_industrial else "VIRTUAL",
            management_method="GATEWAY_MANAGED" if is_industrial else "VES_MANAGED",
            # Device stays INACTIVE until credential provisioning & activation (Phase 5A.3.3/5A.3.6).
            status="INACTIVE",
            enrollment_status="PENDING",
            is_active=True,
        )
        self.db.add(device)
        self.db.flush()

        for cap_key in payload.capabilities:
            self.db.add(
                DeviceCapability(
                    device_id=device.id,
                    capability_key=cap_key,
                    display_name=cap_key.replace("_", " ").title(),
                    category="enrollment",
                    supported=True,
                    source="enrollment",
                )
            )

        enrollment = existing_enrollment or DeviceEnrollment(
            enrollment_token_id=token_record.id,
            project_id=project.id,
            gateway_id=gateway.id,
            external_device_id=payload.external_device_id,
            device_name=payload.device_name,
        )
        enrollment.enrollment_token_id = token_record.id
        enrollment.device_id = device.id
        enrollment.device_name = payload.device_name
        enrollment.model = payload.model
        enrollment.firmware_version = payload.firmware_version
        enrollment.connectivity_protocol = protocol
        enrollment.capabilities_json = json.dumps(payload.capabilities)
        enrollment.template_id = token_record.template_id
        enrollment.idempotency_key = idempotency_key
        enrollment.status = "PENDING"
        enrollment.attempt_count = (existing_enrollment.attempt_count + 1) if existing_enrollment else 1
        enrollment.last_error = None
        enrollment.source_ip = source_ip
        enrollment.last_attempt_at = now
        enrollment.enrolled_at = now
        if existing_enrollment is None:
            self.db.add(enrollment)
        self.db.flush()

        _write_audit_event(
            self.db,
            action="DEVICE_ENROLLED",
            status_str="Success",
            resource_type="device",
            resource_id=device.id,
            ip_address=source_ip,
            details={
                "enrollment_id": enrollment.id,
                "token_id": token_record.token_id,
                "external_device_id": payload.external_device_id,
                "device_code": device.code,
                "project_id": project.id,
                "gateway_id": gateway.id,
                "template_id": token_record.template_id,
                "connectivity_protocol": protocol,
                "capabilities": payload.capabilities,
            },
        )

        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raced = self.repo.get_enrollment_by_gateway_external_id(
                gateway.id,
                payload.external_device_id,
            )
            if raced and raced.device_id:
                raced_device = self.db.get(Device, raced.device_id)
                if raced_device:
                    return (
                        self._build_replay_response(
                            raced,
                            raced_device,
                            token_record=token_record,
                            source_ip=source_ip,
                        ),
                        False,
                    )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Concurrent enrollment conflict; please retry.",
            )

        self.db.refresh(device)
        self.db.refresh(enrollment)

        return (
            EnrollmentRegisterResponse(
                enrollment_id=enrollment.id,
                device_id=device.id,
                device_code=device.code,
                external_device_id=enrollment.external_device_id,
                device_name=device.name,
                project_id=enrollment.project_id,
                gateway_id=enrollment.gateway_id,
                template_id=enrollment.template_id,
                connectivity_protocol=device.connectivity_protocol,
                capabilities=enrollment.capabilities,
                status=enrollment.status,
                idempotent_replay=False,
                enrolled_at=enrollment.enrolled_at,
                message="Device enrolled successfully. Awaiting credential provisioning.",
            ),
            True,
        )
