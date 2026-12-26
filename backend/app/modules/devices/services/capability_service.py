"""
app/modules/devices/services/capability_service.py

Manages declared device capabilities and command authorization.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.modules.devices.models.device import Device
from app.modules.devices.models.device_capability import DeviceCapability


VES_DEFAULT_CAPABILITIES: list[dict[str, Any]] = [
    {
        "capability_key": "START_SIMULATION",
        "display_name": "Start simulation",
        "category": "simulation",
        "supported": True,
        "source": "ves_provisioner",
        "params_schema": {},
    },
    {
        "capability_key": "PAUSE_SIMULATION",
        "display_name": "Pause simulation",
        "category": "simulation",
        "supported": True,
        "source": "ves_provisioner",
        "params_schema": {},
    },
    {
        "capability_key": "RESTART_SIMULATION",
        "display_name": "Restart simulation",
        "category": "simulation",
        "supported": True,
        "source": "ves_provisioner",
        "params_schema": {},
    },
    {
        "capability_key": "SET_SAMPLING_INTERVAL",
        "display_name": "Set sampling interval",
        "category": "simulation",
        "supported": True,
        "source": "ves_provisioner",
        "params_schema": {"interval": {"type": "number", "min": 1, "max": 3600, "unit": "s"}},
    },
    {
        "capability_key": "INJECT_FAULT",
        "display_name": "Inject simulated fault",
        "category": "simulation",
        "supported": True,
        "source": "ves_provisioner",
        "params_schema": {"fault_code": {"type": "string"}, "duration_sec": {"type": "number"}},
    },
    {
        "capability_key": "CONFIGURE_SENSOR_PROFILES",
        "display_name": "Configure sensor profiles",
        "category": "simulation",
        "supported": True,
        "source": "ves_provisioner",
        "params_schema": {"profiles": {"type": "object"}},
    },
]

LINUX_SSH_DEFAULT_CAPABILITIES: list[dict[str, Any]] = [
    {
        "capability_key": "RESTART",
        "display_name": "Restart device",
        "category": "lifecycle",
        "supported": True,
        "source": "linux_profile_default",
        "params_schema": {},
    },
    {
        "capability_key": "FACTORY_RESET",
        "display_name": "Factory reset",
        "category": "lifecycle",
        "supported": True,
        "source": "linux_profile_default",
        "params_schema": {},
    },
    {
        "capability_key": "RELAY_SET",
        "display_name": "Set relay state",
        "category": "actuator",
        "supported": True,
        "source": "linux_profile_default",
        "params_schema": {"pin": {"type": "integer"}, "state": {"type": "boolean"}},
    },
    {
        "capability_key": "SET_INTERVAL",
        "display_name": "Set reporting interval",
        "category": "config",
        "supported": True,
        "source": "linux_profile_default",
        "params_schema": {"interval": {"type": "integer", "min": 1}},
    },
]


class DeviceCapabilityItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    capability_key: str = Field(..., min_length=1, max_length=60)
    display_name: str = Field(..., min_length=1, max_length=120)
    category: str = Field("command", max_length=40)
    supported: bool = True
    source: str = Field("manual", max_length=40)
    params_schema: Optional[dict[str, Any]] = None


class DeviceCapabilityListResponse(BaseModel):
    device_id: str
    device_category: str
    management_method: str
    explicitly_declared: bool
    capabilities: list[DeviceCapabilityItem]


class DeviceCapabilityUpdateRequest(BaseModel):
    capabilities: list[DeviceCapabilityItem]


def _parse_params_schema(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


class CapabilityService:
    @staticmethod
    def _get_device_or_404(db: Session, device_id: str) -> Device:
        device = db.get(Device, device_id)
        if not device:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Device not found",
            )
        return device

    @classmethod
    def get_capabilities(cls, db: Session, device_id: str) -> DeviceCapabilityListResponse:
        device = cls._get_device_or_404(db, device_id)
        rows = db.execute(
            select(DeviceCapability)
            .where(DeviceCapability.device_id == device_id)
            .order_by(DeviceCapability.capability_key.asc())
        ).scalars().all()

        if rows:
            items = [
                DeviceCapabilityItem(
                    capability_key=r.capability_key,
                    display_name=r.display_name,
                    category=r.category,
                    supported=bool(r.supported),
                    source=r.source,
                    params_schema=_parse_params_schema(r.params_schema_json),
                )
                for r in rows
            ]
            return DeviceCapabilityListResponse(
                device_id=device.id,
                device_category=device.device_category or "UNCLASSIFIED",
                management_method=device.management_method or "MANUAL",
                explicitly_declared=True,
                capabilities=items,
            )

        # Fallback profile defaults ONLY for Linux / SSH-managed physical devices
        if device.management_method == "SSH_MANAGED" or device.device_category == "LINUX":
            defaults = [DeviceCapabilityItem(**item) for item in LINUX_SSH_DEFAULT_CAPABILITIES]
        else:
            defaults = []

        return DeviceCapabilityListResponse(
            device_id=device.id,
            device_category=device.device_category or "UNCLASSIFIED",
            management_method=device.management_method or "MANUAL",
            explicitly_declared=False,
            capabilities=defaults,
        )

    @classmethod
    def replace_capabilities(
        cls,
        db: Session,
        device_id: str,
        items: list[DeviceCapabilityItem],
        *,
        default_source: str = "manual",
    ) -> DeviceCapabilityListResponse:
        cls._get_device_or_404(db, device_id)

        db.execute(delete(DeviceCapability).where(DeviceCapability.device_id == device_id))
        seen_keys: set[str] = set()
        for item in items:
            norm_key = item.capability_key.strip().upper()
            if not norm_key or norm_key in seen_keys:
                continue
            seen_keys.add(norm_key)
            db.add(
                DeviceCapability(
                    device_id=device_id,
                    capability_key=norm_key,
                    display_name=item.display_name.strip(),
                    category=(item.category or "command").strip(),
                    supported=bool(item.supported),
                    source=(item.source or default_source).strip(),
                    params_schema_json=(
                        json.dumps(item.params_schema)
                        if item.params_schema is not None
                        else None
                    ),
                )
            )

        db.commit()
        return cls.get_capabilities(db, device_id)

    @classmethod
    def ensure_command_supported(
        cls,
        db: Session,
        device: Device,
        command_type: str,
    ) -> None:
        normalized_cmd = (command_type or "").strip().upper()
        cap_response = cls.get_capabilities(db, device.id)
        supported_keys = {
            c.capability_key.strip().upper()
            for c in cap_response.capabilities
            if c.supported
        }

        if normalized_cmd not in supported_keys:
            if not cap_response.capabilities:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Command '{normalized_cmd}' is not supported: device '{device.code}' "
                        f"({cap_response.device_category}/{cap_response.management_method}) has no declared command capabilities."
                    ),
                )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Command '{normalized_cmd}' is not supported by device '{device.code}'. "
                    f"Supported capabilities: {', '.join(sorted(supported_keys)) or 'none'}."
                ),
            )
