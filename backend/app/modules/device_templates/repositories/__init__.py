"""
app/modules/device_templates/repositories/__init__.py

Central exports for Phase 5A.3.2-C template repositories.
"""

from app.modules.device_templates.repositories.assignment_repository import (
    DeviceTemplateAssignmentRepository,
)
from app.modules.device_templates.repositories.sensor_repository import (
    DeviceTemplateSensorRepository,
)
from app.modules.device_templates.repositories.snapshot_repository import (
    DeviceTemplateSnapshotRepository,
)
from app.modules.device_templates.repositories.template_repository import (
    DeviceTemplateRepository,
)
from app.modules.device_templates.repositories.version_repository import (
    DeviceTemplateVersionRepository,
)

__all__ = [
    "DeviceTemplateAssignmentRepository",
    "DeviceTemplateRepository",
    "DeviceTemplateSensorRepository",
    "DeviceTemplateSnapshotRepository",
    "DeviceTemplateVersionRepository",
]
