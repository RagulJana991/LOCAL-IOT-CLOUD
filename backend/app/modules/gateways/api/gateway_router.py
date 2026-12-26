"""
app/modules/gateways/api/gateway_router.py

FastAPI router for the Gateways endpoints.

Mounted at: /
This router handles hierarchical project-scoped gateway endpoints
as well as gateway-specific endpoints.

Endpoints
---------
POST   /projects/{project_id}/gateways/    Create a new gateway
GET    /projects/{project_id}/gateways/    List gateways for a project
GET    /gateways/{gateway_id}              Get a single gateway by UUID
PATCH  /gateways/{gateway_id}              Partially update a gateway (PATCH)
PUT    /gateways/{gateway_id}              Partially update a gateway (PUT alias)
DELETE /gateways/{gateway_id}              Soft-delete a gateway
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.database.session import get_db
from app.modules.gateways.dependencies import get_gateway_service
from app.modules.gateways.models.gateway import Gateway
from app.modules.licensing.dependencies import check_feature_limit
from app.modules.gateways.schemas.gateway import (
    PROTOCOL_PATTERN,
    STATUS_PATTERN,
    GatewayCreate,
    GatewayFilter,
    GatewayListResponse,
    GatewayResponse,
    GatewayUpdate,
    GatewayVerifyRequest,
    GatewayVerifyResponse,
)
from app.modules.gateways.services.connection_verifier import verify_pre_save_gateway_config
from app.modules.gateways.services.gateway_service import GatewayService

from app.core.access_scope import AccessScope, get_access_scope
from app.core.tenant_guard import TenantGuard

router = APIRouter(
    tags=["Gateways"],
)


# ---------------------------------------------------------------------------
# POST /projects/{project_id}/gateways/
# ---------------------------------------------------------------------------

@router.post(
    "/projects/{project_id}/gateways/",
    response_model=GatewayResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create gateway",
    description="Create a new gateway under a specific project.",
)
def create_gateway(
    project_id: str,
    payload: GatewayCreate,
    db: Session = Depends(get_db),
    svc: GatewayService = Depends(get_gateway_service),
    scope: AccessScope = Depends(get_access_scope),
) -> GatewayResponse:
    TenantGuard.project(db, project_id, scope)
    
    # -----------------------------------------------------------------------
    # License Enforcement: Check total active gateway count against feature limits
    # -----------------------------------------------------------------------
    current_count = db.query(Gateway).filter(Gateway.is_active == True).count()
    check_feature_limit("gateways", current_count)
    
    # Delegate business logic and persistence to GatewayService layer
    return svc.create_gateway(db, project_id, payload)


# ---------------------------------------------------------------------------
# GET /projects/{project_id}/gateways/
# ---------------------------------------------------------------------------

@router.get(
    "/projects/{project_id}/gateways/",
    response_model=GatewayListResponse,
    summary="List gateways",
    description="List all gateways belonging to a project with optional search, status, and protocol filtering.",
)
def list_gateways(
    project_id: str,
    search: str | None = Query(None, description="Keyword search across name and code"),
    gateway_status: str | None = Query(
        None,
        alias="status",
        pattern=STATUS_PATTERN,
        description="Filter by gateway lifecycle status",
    ),
    protocol: str | None = Query(
        None,
        pattern=PROTOCOL_PATTERN,
        description="Filter by connection protocol",
    ),
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE, description="Items per page"),
    db: Session = Depends(get_db),
    svc: GatewayService = Depends(get_gateway_service),
    scope: AccessScope = Depends(get_access_scope),
) -> GatewayListResponse:
    TenantGuard.project(db, project_id, scope)
    filters = GatewayFilter(
        search=search,
        status=gateway_status,
        protocol=protocol,
        page=page,
        page_size=page_size,
    )
    return svc.list_gateways(db, project_id, filters)


# ---------------------------------------------------------------------------
# GET /gateways/{gateway_id}
# ---------------------------------------------------------------------------

@router.get(
    "/gateways/{gateway_id}",
    response_model=GatewayResponse,
    summary="Get gateway",
    description="Fetch details of a single gateway by UUID.",
)
def get_gateway(
    gateway_id: str,
    db: Session = Depends(get_db),
    svc: GatewayService = Depends(get_gateway_service),
    scope: AccessScope = Depends(get_access_scope),
) -> GatewayResponse:
    TenantGuard.gateway(db, gateway_id, scope)
    return svc.get_gateway(db, gateway_id)


# ---------------------------------------------------------------------------
# PATCH /gateways/{gateway_id}
# ---------------------------------------------------------------------------

@router.patch(
    "/gateways/{gateway_id}",
    response_model=GatewayResponse,
    summary="Partially update gateway (PATCH)",
    description="Partially update a gateway's fields. Only fields provided in the body are modified.",
)
def patch_gateway(
    gateway_id: str,
    payload: GatewayUpdate,
    db: Session = Depends(get_db),
    svc: GatewayService = Depends(get_gateway_service),
    scope: AccessScope = Depends(get_access_scope),
) -> GatewayResponse:
    TenantGuard.gateway(db, gateway_id, scope)
    return svc.update_gateway(db, gateway_id, payload)


# ---------------------------------------------------------------------------
# PUT /gateways/{gateway_id}
# ---------------------------------------------------------------------------

@router.put(
    "/gateways/{gateway_id}",
    response_model=GatewayResponse,
    summary="Update gateway (PUT)",
    description="Update a gateway's fields. Works exactly like PATCH (partial update).",
)
def put_gateway(
    gateway_id: str,
    payload: GatewayUpdate,
    db: Session = Depends(get_db),
    svc: GatewayService = Depends(get_gateway_service),
    scope: AccessScope = Depends(get_access_scope),
) -> GatewayResponse:
    TenantGuard.gateway(db, gateway_id, scope)
    return svc.update_gateway(db, gateway_id, payload)


# ---------------------------------------------------------------------------
# DELETE /gateways/{gateway_id}
# ---------------------------------------------------------------------------

@router.delete(
    "/gateways/{gateway_id}",
    summary="Delete gateway",
    description="Permanently delete a gateway and all nested devices and sensors.",
    status_code=status.HTTP_200_OK,
)
def delete_gateway(
    gateway_id: str,
    db: Session = Depends(get_db),
    svc: GatewayService = Depends(get_gateway_service),
    scope: AccessScope = Depends(get_access_scope),
) -> dict:
    TenantGuard.gateway(db, gateway_id, scope)
    return svc.delete_gateway(db, gateway_id)


# ---------------------------------------------------------------------------
# POST /projects/{project_id}/gateways/verify-connection
# ---------------------------------------------------------------------------

@router.post(
    "/projects/{project_id}/gateways/verify-connection",
    response_model=GatewayVerifyResponse,
    summary="Verify gateway connection (pre-save)",
    description="Run protocol-specific pre-save connectivity checks for a gateway configuration.",
)
def verify_project_gateway_connection(
    project_id: str,
    payload: GatewayVerifyRequest,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> GatewayVerifyResponse:
    TenantGuard.project(db, project_id, scope)
    return verify_pre_save_gateway_config(payload, db=db)


# ---------------------------------------------------------------------------
# POST /gateways/{gateway_id}/verify-connection
# ---------------------------------------------------------------------------

@router.post(
    "/gateways/{gateway_id}/verify-connection",
    response_model=GatewayVerifyResponse,
    summary="Verify saved gateway connection",
    description="Verify live connectivity for a saved gateway using its protocol-specific strategy.",
)
def verify_saved_gateway_connection(
    gateway_id: str,
    payload: GatewayVerifyRequest | None = None,
    db: Session = Depends(get_db),
    svc: GatewayService = Depends(get_gateway_service),
    scope: AccessScope = Depends(get_access_scope),
) -> GatewayVerifyResponse:
    TenantGuard.gateway(db, gateway_id, scope)
    return svc.verify_connection(db, gateway_id, payload)
