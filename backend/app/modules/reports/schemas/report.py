from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ReportFilter(BaseModel):
    organization_id: Optional[str] = None
    tenant_id: Optional[str] = None
    project_id: Optional[str] = None
    gateway_id: Optional[str] = None
    device_id: Optional[str] = None
    sensor_id: Optional[str] = None
    sensor_codes: Optional[List[str]] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    all_history: bool = False
    include_telemetry: Optional[bool] = None


class ReportRequest(BaseModel):
    report_type: str = Field(
        ...,
        description="devices, device, telemetry, alerts, rules, gateways, gateway, project, or dashboard",
    )
    format: str = Field("pdf", description="pdf, excel, or csv")
    filters: Optional[ReportFilter] = None
    include_telemetry: Optional[bool] = None


class ReportExportJobResponse(BaseModel):
    job_id: str
    status: str
    report_type: str
    format: str
    total_readings: Optional[int] = None
    truncated: bool = False
    created_at: datetime
    completed_at: Optional[datetime] = None
    error: Optional[str] = None
    download_url: Optional[str] = None
