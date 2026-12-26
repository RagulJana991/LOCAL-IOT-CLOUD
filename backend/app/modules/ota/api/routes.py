from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.modules.devices.models.device import Device
from app.modules.gateways.models.gateway import Gateway
from app.modules.ota.models.deployment import Deployment
from app.modules.ota.models.deployment_device import DeploymentDevice
from app.modules.ota.models.firmware import Firmware
from app.modules.ota.schemas.firmware import DeviceOTAProgressRequest
from app.modules.ota.services.rollout_service import RolloutService
from app.modules.projects.models.project import Project
from app.modules.telemetry.dependencies import get_authenticated_device
from app.modules.tenants.models.tenant import Tenant

router = APIRouter(prefix="/ota", tags=["OTA"])


@router.post(
    "/devices/progress",
    status_code=status.HTTP_200_OK,
)
def report_ota_progress(
    request: DeviceOTAProgressRequest,
    db: Session = Depends(get_db),
    authenticated_device: Device = Depends(get_authenticated_device),
):
    try:
        result = RolloutService.report_device_progress(
            db=db,
            authenticated_device=authenticated_device,
            deployment_id=request.deployment_id,
            status=request.status,
            progress_percent=request.progress_percent,
            failure_reason=request.failure_reason,
        )
        return {
            "deployment_id": result.deployment_id,
            "device_id": result.device_id,
            "status": result.status,
            "progress_percent": result.progress_percent,
        }
    except ValueError as exc:
        message = str(exc)
        if message in {
            "Deployment not found.",
            "This device is not a target of the deployment.",
        }:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Deployment or target device not found.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=message,
        ) from exc


@router.get("/firmware/{firmware_id}/download")
def download_firmware(
    firmware_id: str,
    db: Session = Depends(get_db),
    authenticated_device: Device = Depends(get_authenticated_device),
):
    query = (
        select(Firmware.file_path, Firmware.original_filename)
        .join(
            Deployment,
            Deployment.firmware_id == Firmware.id,
        )
        .join(
            DeploymentDevice,
            DeploymentDevice.deployment_id == Deployment.id,
        )
        .join(
            Device,
            Device.id == DeploymentDevice.device_id,
        )
        .join(
            Gateway,
            Gateway.id == Device.gateway_id,
        )
        .join(
            Project,
            Project.id == Gateway.project_id,
        )
        .join(
            Tenant,
            Tenant.id == Project.tenant_id,
        )
        .where(
            Firmware.id == firmware_id,
            Firmware.status == "RELEASED",
            Deployment.status == "RUNNING",
            Deployment.organization_id == Firmware.organization_id,
            Tenant.organization_id == Firmware.organization_id,
            DeploymentDevice.device_id == authenticated_device.id,
            DeploymentDevice.status.in_(["PENDING", "DOWNLOADING"]),
        )
        .limit(1)
    )
    result = db.execute(query).first()
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Firmware not found or download not authorized.",
        )
    file_path = Path(result.file_path)
    original_filename = result.original_filename
    if not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Firmware file not found.",
        )

    def file_iterator():
        with file_path.open("rb") as firmware_file:
            while chunk := firmware_file.read(1024 * 1024):
                yield chunk

    return StreamingResponse(
        file_iterator(),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{Path(original_filename).name}"'
            ),
        },
    )
