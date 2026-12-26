"""
app/modules/device_provisioning/services/provisioning_service.py

Service layer for executing and tracking device provisioning workflows.
"""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.modules.device_provisioning.models.device_agent import DeviceAgent
from app.modules.device_provisioning.models.hardware_component import HardwareComponent
from app.modules.device_provisioning.models.provisioning_job import ProvisioningJob
from app.modules.device_provisioning.repositories.connection_repository import ConnectionRepository
from app.modules.device_provisioning.services.connection_service import ConnectionService
from app.modules.device_provisioning.services.discovery_service import DiscoveryService
from app.modules.device_provisioning.services.virtual_provisioner import VirtualProvisioner
from app.modules.devices.models.device import Device
from app.shared.exceptions.provisioning import ProvisioningJobNotFound


class ProvisioningService:

    def __init__(self, db: Session):
        self.db = db
        self.repo = ConnectionRepository(db)
        self.conn_svc = ConnectionService(db)
        self.disc_svc = DiscoveryService(db)

    def start_provisioning(
        self,
        device_id: str,
        job_type: str = "FULL_PROVISION",
    ) -> ProvisioningJob:
        """
        Executes end-to-end provisioning pipeline:
        Connection Test -> Agent Detect & Install -> Hardware Discovery -> Completed
        """
        device = self.db.get(Device, device_id)
        if not device:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Device not found",
            )

        mgmt = (device.management_method or "MANUAL").upper()
        category = (device.device_category or "UNCLASSIFIED").upper()

        if mgmt == "VES_MANAGED" or category == "VIRTUAL":
            res = VirtualProvisioner.provision_virtual_device(self.db, device_id)
            job_row = self.repo.get_job_by_id(res.job.id)
            if job_row is None:
                raise ProvisioningJobNotFound()
            return job_row

        if mgmt in {"GATEWAY_MANAGED", "EXTERNALLY_MANAGED", "MANUAL"} and category in {
            "EMBEDDED",
            "INDUSTRIAL",
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Device '{device.code}' uses {mgmt} management ({category}); "
                    "configure protocol connectivity and credentials instead of SSH provisioning."
                ),
            )

        job = self.repo.create_job(
            device_id=device_id,
            job_type=job_type,
            status_str="RUNNING",
            current_step="CONNECTION_TEST",
            message="Initiating remote SSH connection test...",
        )

        try:
            # Step 1: CONNECTION_TEST
            test_res = self.conn_svc.test_connection(device_id)
            if not test_res.success:
                return self.repo.update_job_progress(
                    job=job,
                    status_str="FAILED",
                    current_step="CONNECTION_TEST",
                    message=f"Connection test failed: {test_res.message}",
                )

            # Step 2: AGENT_DETECT
            self.repo.update_job_progress(
                job=job,
                status_str="RUNNING",
                current_step="AGENT_DETECT",
                message="Detecting localiot-agent on edge device...",
            )
            self.disc_svc.detect_or_install_agent(device_id)

            # Step 3: HARDWARE_DISCOVERY
            self.repo.update_job_progress(
                job=job,
                status_str="RUNNING",
                current_step="HARDWARE_DISCOVERY",
                message="Scanning hardware buses (GPIO, I2C, SPI, UART, USB)...",
            )
            self.disc_svc.run_hardware_discovery(device_id)

            # Step 4: SUCCESS
            return self.repo.update_job_progress(
                job=job,
                status_str="SUCCESS",
                current_step="COMPLETED",
                message="Provisioning completed successfully. All hardware components & agent active.",
            )

        except Exception as exc:
            return self.repo.update_job_progress(
                job=job,
                status_str="FAILED",
                current_step=job.current_step,
                message=f"Provisioning error: {str(exc)}",
            )

    def get_job(self, job_id: str) -> ProvisioningJob:
        job = self.repo.get_job_by_id(job_id)
        if not job:
            raise ProvisioningJobNotFound()
        return job

    def get_hardware(self, device_id: str) -> list[HardwareComponent]:
        return self.disc_svc.list_hardware(device_id)

    def get_agent(self, device_id: str) -> DeviceAgent:
        return self.disc_svc.get_agent(device_id)
