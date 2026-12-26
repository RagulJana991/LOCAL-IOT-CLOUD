from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.devices.models.device import Device
from app.modules.gateways.models.gateway import Gateway
from app.modules.ota.models.deployment import Deployment, DeploymentStatus, RolloutStrategy
from app.modules.ota.models.deployment_device import DeploymentDevice, DeploymentDeviceStatus
from app.modules.ota.models.firmware import Firmware
from app.modules.projects.models.project import Project
from app.modules.tenants.models.tenant import Tenant


class DeploymentService:

    @staticmethod
    def create_deployment(
        db: Session,
        organization_id: str,
        firmware_id: str,
        name: str,
        device_ids: list[str],
        created_by: str | None = None,
        description: str | None = None,
        rollout_strategy: str = "IMMEDIATE",
    ) -> Deployment:
        if not device_ids:
            raise ValueError("At least one target device must be specified.")

        # Duplicate prevention
        unique_device_ids = set(device_ids)
        if len(unique_device_ids) != len(device_ids):
            raise ValueError("Duplicate target device IDs are not allowed.")

        try:
            firmware = db.scalar(
                select(Firmware).where(
                    Firmware.id == firmware_id,
                    Firmware.organization_id == organization_id,
                )
            )
            if firmware is None:
                raise ValueError("Firmware not found.")
            if firmware.status != "RELEASED":
                raise ValueError(
                    "Only RELEASED firmware can be deployed."
                )

            device_statement = (
                select(Device)
                .join(Gateway, Device.gateway_id == Gateway.id)
                .join(Project, Gateway.project_id == Project.id)
                .join(Tenant, Project.tenant_id == Tenant.id)
                .where(
                    Device.id.in_(device_ids),
                    Tenant.organization_id == organization_id,
                    Device.is_active.is_(True),
                )
            )
            devices = list(
                db.scalars(device_statement).all()
            )
            if len(devices) != len(device_ids):
                raise ValueError(
                    "One or more target devices are inactive "
                    "or do not belong to this organization."
                )

            deployment = Deployment(
                organization_id=organization_id,
                firmware_id=firmware_id,
                name=name,
                description=description,
                created_by=created_by,
                status=DeploymentStatus.DRAFT.value,
                rollout_strategy=rollout_strategy,
            )
            db.add(deployment)
            db.flush()

            for device in devices:
                db.add(
                    DeploymentDevice(
                        deployment_id=deployment.id,
                        device_id=device.id,
                        status=DeploymentDeviceStatus.PENDING.value,
                        progress_percent=0,
                    )
                )

            db.commit()
            db.refresh(deployment)
            return deployment
        except Exception:
            db.rollback()
            raise
