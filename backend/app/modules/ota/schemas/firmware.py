from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

class FirmwareBase(BaseModel):
    name : str = Field(min_length=1 , max_length=150)
    version : str = Field(min_length=1 , max_length=50)
    description : str | None = None
    changelog : str | None = None
    target_device_type: str = Field(min_length=1 , max_length=50)
    target_hardware_version: str | None = Field(
        default=None,
        max_length=50,
    )

class FirmwareCreate(FirmwareBase):
    pass

class FirmwareResponse(FirmwareBase):
    model_config = ConfigDict(from_attributes=True)

    id : str
    organization_id : str
    file_size_bytes : int
    checksum_sha256 : str
    signature_algorithm : str | None
    status : str
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class DeviceOTAProgressRequest(BaseModel):
    deployment_id: str = Field(min_length=1, max_length=36)
    status: Literal[
        "DOWNLOADING",
        "INSTALLING",
        "SUCCEEDED",
        "FAILED",
        "CANCELLED",
    ]
    progress_percent: int = Field(ge=0, le=100)
    failure_reason: str | None = Field(
        default=None,
        max_length=2000,
    )