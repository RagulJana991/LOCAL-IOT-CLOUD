"""
app/modules/device_templates/validators/__init__.py

Reusable validation helpers for device templates (Phase 5A.3.2-C).
"""

from app.modules.device_templates.validators.protocol import (
    TEMPLATE_PROTOCOL_CONFIG_SCHEMAS,
    TemplateCoapConfig,
    TemplateHttpConfig,
    TemplateModbusRtuConfig,
    TemplateModbusTcpConfig,
    TemplateMqttConfig,
    TemplateOpcUaConfig,
    TemplateWebSocketConfig,
    validate_capabilities,
    validate_modbus_register_mapping,
    validate_register_overlaps,
    validate_sensor_definition,
    validate_template_protocol_config,
)
from app.modules.device_templates.validators.security import (
    assert_no_forbidden_template_data,
    assert_safe_string_value,
    is_forbidden_template_key,
    is_secret_key,
    sanitize_audit_details,
    validate_metadata_schema,
)

__all__ = [
    "TEMPLATE_PROTOCOL_CONFIG_SCHEMAS",
    "TemplateCoapConfig",
    "TemplateHttpConfig",
    "TemplateModbusRtuConfig",
    "TemplateModbusTcpConfig",
    "TemplateMqttConfig",
    "TemplateOpcUaConfig",
    "TemplateWebSocketConfig",
    "assert_no_forbidden_template_data",
    "assert_safe_string_value",
    "is_forbidden_template_key",
    "is_secret_key",
    "sanitize_audit_details",
    "validate_capabilities",
    "validate_metadata_schema",
    "validate_modbus_register_mapping",
    "validate_register_overlaps",
    "validate_sensor_definition",
    "validate_template_protocol_config",
]
