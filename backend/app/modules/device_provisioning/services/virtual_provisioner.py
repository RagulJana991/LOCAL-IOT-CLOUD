"""
app/modules/device_provisioning/services/virtual_provisioner.py

VES-managed virtual device provisioning workflow (no SSH required):
1. Verify virtual device classification & identity
2. Ensure active MQTT/HTTP credential reference exists (without exposing plaintext secrets)
3. Persist/update typed DeviceProtocolConfig for telemetry & command topics
4. Validate mapped sensors and store simulation profile in device.virtual_config_json
5. Register VES command capabilities (START_SIMULATION, PAUSE_SIMULATION, etc.)
6. Record ProvisioningJob completion
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import Any, Optional

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.device_provisioning.repositories.connection_repository import ConnectionRepository
from app.modules.devices.models.device import Device
from app.modules.devices.models.device_credential import DeviceCredential
from app.modules.devices.schemas.protocol_config import DeviceProtocolConfigUpsertRequest
from app.modules.devices.services.capability_service import (
    CapabilityService,
    DeviceCapabilityItem,
    VES_DEFAULT_CAPABILITIES,
)
from app.modules.devices.services.protocol_config_service import ProtocolConfigService
from app.modules.sensors.models.sensor import Sensor


class VesProvisionRequest(BaseModel):
    broker_host: str = Field("localhost", min_length=1, max_length=255)
    broker_port: int = Field(8883, ge=1, le=65535)
    use_tls: bool = True
    sampling_interval_sec: int = Field(5, ge=1, le=3600)
    simulation_profile: str = Field("default", min_length=1, max_length=100)
    sensor_profiles: dict[str, Any] = Field(default_factory=dict)
    capabilities: Optional[list[str]] = Field(
        None,
        description="Optional subset of VES capability keys to mark supported",
    )


class VesProvisionJobInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    device_id: str
    job_type: str
    status: str
    current_step: Optional[str] = None
    message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class VesProvisionResult(BaseModel):
    job: VesProvisionJobInfo
    device_id: str
    credential_ref: Optional[str] = None
    mapped_sensors: list[str]
    capabilities_registered: list[str]
    protocol: str
    telemetry_topic: str


class VirtualProvisioner:
    @staticmethod
    def provision_virtual_device(
        db: Session,
        device_id: str,
        payload: VesProvisionRequest | None = None,
    ) -> VesProvisionResult:
        req = payload or VesProvisionRequest()
        device = db.get(Device, device_id)
        if not device:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Device not found",
            )

        if (device.management_method or "").upper() != "VES_MANAGED" and (
            device.device_category or ""
        ).upper() != "VIRTUAL":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Device '{device.code}' is classified as "
                    f"{device.device_category}/{device.management_method}. "
                    "VES virtual provisioning requires VIRTUAL / VES_MANAGED classification."
                ),
            )

        repo = ConnectionRepository(db)
        job = repo.create_job(
            device_id=device.id,
            job_type="VES_VIRTUAL_PROVISION",
            status_str="RUNNING",
            current_step="VALIDATE_VIRTUAL_IDENTITY",
            message="Verifying virtual device identity and credential references...",
        )

        # 1. Resolve existing active credential reference (never exposes raw secret)
        primary_cred = db.execute(
            select(DeviceCredential)
            .where(
                DeviceCredential.device_id == device.id,
                DeviceCredential.is_active == True,  # noqa: E712
            )
            .order_by(DeviceCredential.created_at.asc())
        ).scalars().first()
        credential_ref = primary_cred.key_id if primary_cred else None

        # 2. Configure MQTT/HTTP protocol config without requiring SSH
        protocol = (device.connectivity_protocol or "MQTT").upper()
        if protocol not in {"MQTT", "HTTP", "COAP", "WEBSOCKET"}:
            protocol = "MQTT"

        telemetry_topic = f"localiot/v1/devices/{device.id}/telemetry"
        command_topic = f"localiot/v1/devices/{device.id}/commands/+"

        if protocol == "MQTT":
            cfg_body = {
                "broker_host": req.broker_host,
                "broker_port": req.broker_port,
                "use_tls": req.use_tls,
                "client_id": device.id,
                "username": device.id,
                "telemetry_topic": telemetry_topic,
                "command_topic": command_topic,
                "qos": 1,
                "keepalive_seconds": 60,
            }
        elif protocol == "HTTP":
            cfg_body = {
                "request_path": f"/api/v1/devices/{device.id}/telemetry",
                "auth_method": "api_key_header",
                "use_tls": req.use_tls,
                "verify_tls": req.use_tls,
                "reporting_interval_sec": req.sampling_interval_sec,
                "timeout_sec": 10,
                "retry_max_attempts": 3,
                "heartbeat_interval_sec": 30,
            }
        elif protocol == "COAP":
            cfg_body = {
                "host": req.broker_host,
                "udp_port": 5683,
                "resource_uri": "/telemetry",
                "security_mode": "session_hmac",
                "message_type": "CON",
                "session_bootstrap_path": f"/api/v1/devices/{device.id}/coap-session",
                "ack_timeout_sec": 2.0,
                "max_retransmits": 4,
                "reporting_interval_sec": req.sampling_interval_sec,
                "heartbeat_interval_sec": 30,
            }
        else:
            cfg_body = {
                "endpoint_url": f"wss://{req.broker_host}/api/v1/telemetry/ws/devices/{device.id}",
                "direction": "inbound",
                "auth_method": "ticket",
                "reconnect_interval_sec": 5,
                "verify_tls": req.use_tls,
                "heartbeat_interval_sec": 30,
                "ack_timeout_sec": 5,
            }

        ProtocolConfigService.upsert_protocol_config(
            db,
            device.id,
            DeviceProtocolConfigUpsertRequest(
                protocol=protocol,  # type: ignore[arg-type]
                communication_mode=device.communication_mode or "PUSH",  # type: ignore[arg-type]
                credential_ref=credential_ref,
                config=cfg_body,
            ),
        )

        # 3. Map registered sensors & update virtual simulation metadata
        sensors = db.execute(
            select(Sensor).where(Sensor.device_id == device.id)
        ).scalars().all()
        mapped_sensors = [s.code for s in sensors]

        existing_vc = device.virtual_config or {}
        merged_vc = {
            **existing_vc,
            "simulation_engine": "VES",
            "simulation_profile": req.simulation_profile,
            "sampling_interval_sec": req.sampling_interval_sec,
            "mapped_sensors": mapped_sensors,
            "sensor_profiles": req.sensor_profiles or existing_vc.get("sensor_profiles", {}),
            "ssh_required": False,
        }
        device.device_category = "VIRTUAL"
        device.management_method = "VES_MANAGED"
        device.virtual_config_json = json.dumps(merged_vc)
        db.commit()

        # 4. Register VES capabilities
        allowed_subset = (
            {k.strip().upper() for k in req.capabilities}
            if req.capabilities is not None
            else None
        )
        cap_items = [
            DeviceCapabilityItem(
                capability_key=cap["capability_key"],
                display_name=cap["display_name"],
                category=cap["category"],
                supported=(
                    cap["capability_key"] in allowed_subset
                    if allowed_subset is not None
                    else bool(cap["supported"])
                ),
                source="ves_provisioner",
                params_schema=cap.get("params_schema"),
            )
            for cap in VES_DEFAULT_CAPABILITIES
        ]
        CapabilityService.replace_capabilities(
            db,
            device.id,
            cap_items,
            default_source="ves_provisioner",
        )

        # 5. Complete ProvisioningJob
        job = repo.update_job_progress(
            job,
            status_str="SUCCESS",
            current_step="VES_SIMULATION_READY",
            message=(
                f"Virtual device provisioned for VES simulation ({protocol}, "
                f"{len(mapped_sensors)} mapped sensor(s), credential_ref={credential_ref or 'none'})."
            ),
        )

        return VesProvisionResult(
            job=VesProvisionJobInfo.model_validate(job),
            device_id=device.id,
            credential_ref=credential_ref,
            mapped_sensors=mapped_sensors,
            capabilities_registered=[c.capability_key for c in cap_items if c.supported],
            protocol=protocol,
            telemetry_topic=telemetry_topic,
        )
