"""
app/modules/device_templates

Reusable, version-controlled industrial IoT device templates (Phase 5A.3.2-B).

This milestone delivers the database models, constraints, relationships, and
Alembic migration only. REST API routes, service workflows, and frontend pages
are deferred to Phase 5A.3.2-C+.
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
