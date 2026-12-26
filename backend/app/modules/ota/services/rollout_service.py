from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.commands.schemas.command import CommandCreate
from app.modules.commands.services.command_service import CommandService
from app.modules.devices.models.device import Device
from app.modules.ota.models.deployment import Deployment, DeploymentStatus
from app.modules.ota.models.deployment_device import DeploymentDevice, DeploymentDeviceStatus
from app.modules.ota.models.firmware import Firmware


class RolloutService:

    @staticmethod
    def start_deployment(
        db: Session,
        deployment_id: str,
        organization_id: str,
    ) -> Deployment:
        try:
            deployment = db.scalar(
                select(Deployment)
                .where(
                    Deployment.id == deployment_id,
                    Deployment.organization_id == organization_id,
                )
                .with_for_update()
            )
            if deployment is None:
                raise ValueError("Deployment not found.")
            if deployment.status != "DRAFT":
                raise ValueError(
                    "Only DRAFT deployments can be started."
                )

            firmware = db.scalar(
                select(Firmware).where(
                    Firmware.id == deployment.firmware_id,
                    Firmware.organization_id == organization_id,
                )
            )
            if firmware is None:
                raise ValueError("Firmware not found.")
            if firmware.status != "RELEASED":
                raise ValueError(
                    "Cannot start rollout: Firmware is no longer RELEASED."
                )

            deployment.status = DeploymentStatus.RUNNING.value
            db.commit()
            db.refresh(deployment)
            return deployment
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def update_device_progress(
        db: Session,
        organization_id: str,
        deployment_id: str,
        device_id: str,
        status: str,
        progress_percent: int,
        failure_reason: str | None = None,
    ) -> DeploymentDevice:
        allowed_statuses = {
            "PENDING",
            "DOWNLOADING",
            "INSTALLING",
            "SUCCEEDED",
            "FAILED",
            "CANCELLED",
        }
        if status not in allowed_statuses:
            raise ValueError("Invalid device deployment status.")
        if not 0 <= progress_percent <= 100:
            raise ValueError(
                "Progress must be between 0 and 100."
            )

        if status == "SUCCEEDED" and progress_percent != 100:
            raise ValueError("A successful update requires 100% progress.")
        if status == "FAILED" and not failure_reason:
            raise ValueError("A failure reason is required when status is FAILED.")

        try:
            deployment = db.scalar(
                select(Deployment)
                .where(
                    Deployment.id == deployment_id,
                    Deployment.organization_id == organization_id,
                )
                .with_for_update()
            )
            if deployment is None:
                raise ValueError("Deployment not found.")
            if deployment.status != DeploymentStatus.RUNNING.value:
                raise ValueError(
                    "Device progress can only be updated while deployment is RUNNING."
                )

            device_entry = db.scalar(
                select(DeploymentDevice)
                .where(
                    DeploymentDevice.deployment_id == deployment_id,
                    DeploymentDevice.device_id == device_id,
                )
                .with_for_update()
            )
            if device_entry is None:
                raise ValueError("Device is not part of this deployment.")

            terminal_states = {"SUCCEEDED", "FAILED", "CANCELLED"}
            if device_entry.status in terminal_states:
                raise ValueError(
                    f"Device is already in terminal state '{device_entry.status}' and cannot be updated."
                )

            # Enforce forward transition sequence
            valid_transitions = {
                "PENDING": {"PENDING", "DOWNLOADING", "FAILED", "CANCELLED"},
                "DOWNLOADING": {"DOWNLOADING", "INSTALLING", "FAILED", "CANCELLED"},
                "INSTALLING": {"INSTALLING", "SUCCEEDED", "FAILED", "CANCELLED"},
            }
            if status not in valid_transitions.get(device_entry.status, set()):
                raise ValueError(
                    f"Invalid status transition from '{device_entry.status}' to '{status}'."
                )

            device_entry.status = status
            device_entry.progress_percent = progress_percent
            if failure_reason is not None:
                device_entry.failure_reason = failure_reason

            db.commit()
            db.refresh(device_entry)
            return device_entry
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def dispatch_ota_commands(
        db: Session,
        organization_id: str,
        deployment_id: str,
        firmware_download_url: str,
    ) -> dict[str, object]:
        deployment = db.scalar(
            select(Deployment).where(
                Deployment.id == deployment_id,
                Deployment.organization_id == organization_id,
            )
        )
        if deployment is None:
            raise ValueError("Deployment not found.")
        if deployment.status != "RUNNING":
            raise ValueError(
                "Only RUNNING deployments can dispatch commands."
            )

        firmware = db.scalar(
            select(Firmware).where(
                Firmware.id == deployment.firmware_id,
                Firmware.organization_id == organization_id,
            )
        )
        if firmware is None or firmware.status != "RELEASED":
            raise ValueError(
                "Firmware is not released and cannot be dispatched."
            )

        targets = list(
            db.scalars(
                select(DeploymentDevice).where(
                    DeploymentDevice.deployment_id == deployment_id,
                    DeploymentDevice.status == "PENDING",
                )
            ).all()
        )

        dispatched_device_ids: list[str] = []
        failed_dispatches: list[dict[str, str]] = []

        payload = {
            "firmware_id": firmware.id,
            "version": firmware.version,
            "checksum_sha256": firmware.checksum_sha256,
            "file_size_bytes": firmware.file_size_bytes,
            "download_url": firmware_download_url,
            "deployment_id": deployment.id,
            "signature": firmware.signature,
            "signature_algorithm": firmware.signature_algorithm,
        }

        for target in targets:
            try:
                cmd = CommandCreate(
                    command_type="OTA_UPDATE",
                    payload=payload,
                    expires_in_seconds=3600,
                )
                CommandService.enqueue_command(db, target.device_id, cmd)
                dispatched_device_ids.append(target.device_id)
            except Exception as e:
                failed_dispatches.append({
                    "device_id": target.device_id,
                    "error": str(e),
                })

        return {
            "deployment_id": deployment_id,
            "total_targets": len(targets),
            "dispatched_count": len(dispatched_device_ids),
            "failed_count": len(failed_dispatches),
            "dispatched_device_ids": dispatched_device_ids,
            "failed_dispatches": failed_dispatches,
        }

    @staticmethod
    def report_device_progress(
        db: Session,
        authenticated_device: Device,
        deployment_id: str,
        status: str,
        progress_percent: int,
        failure_reason: str | None = None,
    ) -> DeploymentDevice:
        target = db.scalar(
            select(DeploymentDevice)
            .where(
                DeploymentDevice.deployment_id == deployment_id,
                DeploymentDevice.device_id == authenticated_device.id,
            )
        )
        if target is None:
            raise ValueError(
                "This device is not a target of the deployment."
            )
        deployment = db.scalar(
            select(Deployment).where(
                Deployment.id == deployment_id,
            )
        )
        if deployment is None:
            raise ValueError("Deployment not found.")
        return RolloutService.update_device_progress(
            db=db,
            organization_id=deployment.organization_id,
            deployment_id=deployment_id,
            device_id=authenticated_device.id,
            status=status,
            progress_percent=progress_percent,
            failure_reason=failure_reason,
        )
