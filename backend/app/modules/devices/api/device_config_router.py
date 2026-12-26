"""
app/modules/devices/api/device_config_router.py

Endpoints for device protocol configuration, adapter readiness, and capability declarations.
Mounted before device_router so /devices/protocol-adapters resolves ahead of /devices/{device_id}.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.access_scope import AccessScope, get_access_scope
from app.core.tenant_guard import TenantGuard
from app.database.session import get_db
from app.modules.device_provisioning.services.virtual_provisioner import (
    VesProvisionRequest,
    VesProvisionResult,
    VirtualProvisioner,
)
from app.modules.devices.schemas.protocol_config import (
    DeviceProtocolConfigResponse,
    DeviceProtocolConfigUpsertRequest,
    DeviceProtocolRuntimeResponse,
    ProtocolAdapterStatusResponse,
    ProtocolValidationResponse,
)
from app.modules.devices.services.capability_service import (
    CapabilityService,
    DeviceCapabilityListResponse,
    DeviceCapabilityUpdateRequest,
)
from app.modules.devices.services.protocol_adapter_registry import list_all_protocol_adapters
from app.modules.devices.services.protocol_config_service import ProtocolConfigService

router = APIRouter(tags=["Device Protocol & Capabilities"])


@router.get(
    "/devices/protocol-adapters",
    response_model=list[ProtocolAdapterStatusResponse],
    summary="List protocol adapter readiness",
    description="Distinguishes validated configuration schemas from implemented operational runtime adapters.",
)
def get_protocol_adapters() -> list[ProtocolAdapterStatusResponse]:
    return list_all_protocol_adapters()


@router.get(
    "/devices/{device_id}/protocol-config",
    response_model=DeviceProtocolConfigResponse,
    summary="Get device protocol configuration",
)
def get_device_protocol_config(
    device_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceProtocolConfigResponse:
    TenantGuard.device(db, device_id, scope)
    return ProtocolConfigService.get_protocol_config(db, device_id)


@router.put(
    "/devices/{device_id}/protocol-config",
    response_model=DeviceProtocolConfigResponse,
    summary="Save device protocol configuration",
)
def put_device_protocol_config(
    device_id: str,
    payload: DeviceProtocolConfigUpsertRequest,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceProtocolConfigResponse:
    TenantGuard.device(db, device_id, scope)
    return ProtocolConfigService.upsert_protocol_config(db, device_id, payload)


@router.post(
    "/devices/{device_id}/protocol-config/validate",
    response_model=ProtocolValidationResponse,
    summary="Validate saved device protocol configuration",
)
def validate_device_protocol_config(
    device_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> ProtocolValidationResponse:
    TenantGuard.device(db, device_id, scope)
    return ProtocolConfigService.validate_protocol_config(db, device_id)


@router.get(
    "/devices/{device_id}/protocol-runtime",
    response_model=DeviceProtocolRuntimeResponse,
    summary="Get device protocol runtime readiness, connection state, and delivery metrics",
)
def get_device_protocol_runtime(
    device_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceProtocolRuntimeResponse:
    TenantGuard.device(db, device_id, scope)
    return ProtocolConfigService.get_protocol_runtime(db, device_id)


@router.get(
    "/devices/{device_id}/industrial-profile",
    summary="Get industrial Modbus TCP equipment config, uplink protocol, and per-sensor register mappings",
)
def get_device_industrial_profile(
    device_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> dict:
    TenantGuard.device(db, device_id, scope)
    return ProtocolConfigService.get_industrial_profile(db, device_id)


@router.post(
    "/devices/{device_id}/verify-southbound",
    summary="Verify southbound Modbus TCP connectivity without generating telemetry measurements",
)
def verify_device_southbound(
    device_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> dict:
    TenantGuard.device(db, device_id, scope)
    return ProtocolConfigService.verify_southbound_modbus_tcp(db, device_id)


@router.get(
    "/devices/{device_id}/capabilities",
    response_model=DeviceCapabilityListResponse,
    summary="Get device command and operation capabilities",
)
def get_device_capabilities(
    device_id: str,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceCapabilityListResponse:
    TenantGuard.device(db, device_id, scope)
    return CapabilityService.get_capabilities(db, device_id)


@router.put(
    "/devices/{device_id}/capabilities",
    response_model=DeviceCapabilityListResponse,
    summary="Replace device command and operation capabilities",
)
def put_device_capabilities(
    device_id: str,
    payload: DeviceCapabilityUpdateRequest,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> DeviceCapabilityListResponse:
    TenantGuard.device(db, device_id, scope)
    return CapabilityService.replace_capabilities(db, device_id, payload.capabilities)


@router.post(
    "/devices/{device_id}/provision/ves",
    response_model=VesProvisionResult,
    summary="Provision a VES-managed virtual device without SSH",
)
def provision_ves_virtual_device(
    device_id: str,
    payload: VesProvisionRequest | None = None,
    db: Session = Depends(get_db),
    scope: AccessScope = Depends(get_access_scope),
) -> VesProvisionResult:
    TenantGuard.device(db, device_id, scope)
    return VirtualProvisioner.provision_virtual_device(db, device_id, payload)
