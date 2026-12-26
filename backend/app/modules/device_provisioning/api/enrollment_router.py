"""
app/modules/device_provisioning/api/enrollment_router.py

Phase 5A.3.1 Device Identity & Enrollment API routers.

Two routers are exported so `api/v1/router.py` enforces authentication cleanly:
  - admin_router  (mounted under user_auth):
      POST   /api/v1/enrollment/tokens
      GET    /api/v1/enrollment/tokens
      DELETE /api/v1/enrollment/tokens/{id}
      GET    /api/v1/enrollment/enrollments
  - public_router (enrollment-token auth via Authorization header ONLY):
      POST   /api/v1/enrollment/register
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope, get_access_scope
from app.core.auth import get_current_user
from app.database.session import get_db
from app.modules.device_provisioning.schemas.enrollment import (
    DeviceEnrollmentRecordResponse,
    EnrollmentRegisterRequest,
    EnrollmentRegisterResponse,
    EnrollmentTokenCreate,
    EnrollmentTokenCreated,
    EnrollmentTokenResponse,
)
from app.modules.device_provisioning.services.enrollment_service import EnrollmentService
from app.modules.users.models.user import User


admin_router = APIRouter(
    prefix="/enrollment",
    tags=["Device Enrollment"],
)

public_router = APIRouter(
    prefix="/enrollment",
    tags=["Device Enrollment"],
)


def _client_ip(request: Request) -> str | None:
    if request.client is None:
        return None
    return request.client.host


def _user_display_name(user: User) -> str | None:
    first = getattr(user, "first_name", "") or ""
    last = getattr(user, "last_name", "") or ""
    full = f"{first} {last}".strip()
    return full or getattr(user, "name", None) or getattr(user, "email", None)


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Enrollment token is required in the Authorization header.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header must use Bearer scheme.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return parts[1].strip()


# ---------------------------------------------------------------------------
# Admin JWT endpoints
# ---------------------------------------------------------------------------

@admin_router.post(
    "/tokens",
    response_model=EnrollmentTokenCreated,
    status_code=status.HTTP_201_CREATED,
    summary="Create device enrollment token",
    description=(
        "Issue a scoped, expiring, hashed enrollment token for a project and gateway. "
        "The raw token is returned only once."
    ),
)
def create_enrollment_token(
    payload: EnrollmentTokenCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
) -> EnrollmentTokenCreated:
    service = EnrollmentService(db)
    return service.create_token(
        payload,
        scope,
        created_by=getattr(current_user, "id", None),
        created_by_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )


@admin_router.get(
    "/tokens",
    response_model=list[EnrollmentTokenResponse],
    summary="List device enrollment tokens",
    description="List enrollment tokens within the caller's organization/tenant scope. Never returns secret hashes.",
)
def list_enrollment_tokens(
    project_id: str | None = Query(None),
    gateway_id: str | None = Query(None),
    include_revoked: bool = Query(True),
    include_expired: bool = Query(True),
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> list[EnrollmentTokenResponse]:
    service = EnrollmentService(db)
    return service.list_tokens(
        scope,
        project_id=project_id,
        gateway_id=gateway_id,
        include_revoked=include_revoked,
        include_expired=include_expired,
    )


@admin_router.delete(
    "/tokens/{token_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke device enrollment token",
)
def revoke_enrollment_token(
    token_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    scope: AccessScope = Depends(get_access_scope),
):
    service = EnrollmentService(db)
    service.revoke_token(
        token_id,
        scope,
        revoked_by=getattr(current_user, "id", None),
        revoked_by_name=_user_display_name(current_user),
        ip_address=_client_ip(request),
    )
    return None


@admin_router.get(
    "/enrollments",
    response_model=list[DeviceEnrollmentRecordResponse],
    summary="List device enrollment records",
)
def list_device_enrollments(
    project_id: str | None = Query(None),
    gateway_id: str | None = Query(None),
    enrollment_status: str | None = Query(None, alias="status"),
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> list[DeviceEnrollmentRecordResponse]:
    service = EnrollmentService(db)
    return service.list_enrollments(
        scope,
        project_id=project_id,
        gateway_id=gateway_id,
        status_filter=enrollment_status,
    )


# ---------------------------------------------------------------------------
# Device registration endpoint (Enrollment token in Authorization header)
# ---------------------------------------------------------------------------

@public_router.post(
    "/register",
    response_model=EnrollmentRegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new device using an enrollment token",
    description=(
        "Enrollment token MUST be provided via `Authorization: Bearer <token>` over HTTPS, "
        "never in the request body or URL query parameters."
    ),
)
def register_device(
    payload: EnrollmentRegisterRequest,
    request: Request,
    response: Response,
    authorization: str | None = Header(None, alias="Authorization"),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key", max_length=128),
    db: Session = Depends(get_db),
) -> EnrollmentRegisterResponse:
    # Explicitly reject secrets placed in URL query parameters.
    forbidden_query_keys = {"token", "enrollment_token", "access_token", "secret"}
    if any(k.lower() in forbidden_query_keys for k in request.query_params.keys()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enrollment token must be supplied in the Authorization header, not in the URL.",
        )

    raw_token = _extract_bearer_token(authorization)
    service = EnrollmentService(db)
    result, created = service.register_device(
        raw_token,
        payload,
        idempotency_key=idempotency_key.strip() if idempotency_key else None,
        source_ip=_client_ip(request),
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return result
