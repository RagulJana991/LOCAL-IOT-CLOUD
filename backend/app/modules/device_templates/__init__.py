"""
app/modules/device_templates

Reusable, version-controlled industrial IoT device templates
(Phase 5A.3.2-B database layer & Phase 5A.3.2-C services/REST APIs).
"""

from app.modules.device_templates.models import (
    DeviceTemplate,
    DeviceTemplateAssignment,
    DeviceTemplateSensor,
    DeviceTemplateVersion,
)

__all__ = [
    "DeviceTemplate",
    "DeviceTemplateVersion",
    "DeviceTemplateSensor",
    "DeviceTemplateAssignment",
]
