"""
app/modules/device_templates/constants.py

Domain constants, lifecycle enumerations, audit actions, and configuration
boundary rules for reusable device templates (Phase 5A.3.2-B / 5A.3.2-C).
"""

from __future__ import annotations

from app.core.constants import DataType
from app.modules.devices.schemas.device import (
    VALID_DEVICE_CATEGORIES as DEVICE_CATEGORIES_SET,
    VALID_CONNECTIVITY_PROTOCOLS as CONNECTIVITY_PROTOCOLS_SET,
    VALID_GATEWAY_TRANSPORTS as GATEWAY_TRANSPORTS_SET,
    VALID_MANAGEMENT_METHODS as MANAGEMENT_METHODS_SET,
)

# ---------------------------------------------------------------------------
# Template lifecycle statuses
# ---------------------------------------------------------------------------
TEMPLATE_STATUS_ACTIVE = "ACTIVE"
TEMPLATE_STATUS_INACTIVE = "INACTIVE"
TEMPLATE_STATUS_DEPRECATED = "DEPRECATED"
TEMPLATE_STATUS_ARCHIVED = "ARCHIVED"

VALID_TEMPLATE_STATUSES: tuple[str, ...] = (
    TEMPLATE_STATUS_ACTIVE,
    TEMPLATE_STATUS_INACTIVE,
    TEMPLATE_STATUS_DEPRECATED,
    TEMPLATE_STATUS_ARCHIVED,
)

# ---------------------------------------------------------------------------
# Template version lifecycle statuses
# ---------------------------------------------------------------------------
TEMPLATE_VERSION_STATUS_DRAFT = "DRAFT"
TEMPLATE_VERSION_STATUS_PUBLISHED = "PUBLISHED"
TEMPLATE_VERSION_STATUS_DEPRECATED = "DEPRECATED"

VALID_TEMPLATE_VERSION_STATUSES: tuple[str, ...] = (
    TEMPLATE_VERSION_STATUS_DRAFT,
    TEMPLATE_VERSION_STATUS_PUBLISHED,
    TEMPLATE_VERSION_STATUS_DEPRECATED,
)

# ---------------------------------------------------------------------------
# Device template assignment sources
# ---------------------------------------------------------------------------
ASSIGNMENT_SOURCE_MANUAL = "MANUAL"
ASSIGNMENT_SOURCE_ENROLLMENT = "ENROLLMENT"
ASSIGNMENT_SOURCE_UPGRADE = "UPGRADE"
ASSIGNMENT_SOURCE_ROLLBACK = "ROLLBACK"

VALID_ASSIGNMENT_SOURCES: tuple[str, ...] = (
    ASSIGNMENT_SOURCE_MANUAL,
    ASSIGNMENT_SOURCE_ENROLLMENT,
    ASSIGNMENT_SOURCE_UPGRADE,
    ASSIGNMENT_SOURCE_ROLLBACK,
)

# ---------------------------------------------------------------------------
# Device template assignment statuses
# ---------------------------------------------------------------------------
ASSIGNMENT_STATUS_ACTIVE = "ACTIVE"
ASSIGNMENT_STATUS_SUPERSEDED = "SUPERSEDED"
ASSIGNMENT_STATUS_REMOVED = "REMOVED"

VALID_ASSIGNMENT_STATUSES: tuple[str, ...] = (
    ASSIGNMENT_STATUS_ACTIVE,
    ASSIGNMENT_STATUS_SUPERSEDED,
    ASSIGNMENT_STATUS_REMOVED,
)

# ---------------------------------------------------------------------------
# Template configuration application statuses (Phase 5A.3.2-E)
# ---------------------------------------------------------------------------
APPLICATION_STATUS_ASSIGNED_ONLY = "ASSIGNED_ONLY"
APPLICATION_STATUS_APPLIED = "APPLIED"
APPLICATION_STATUS_PARTIAL = "PARTIAL"
APPLICATION_STATUS_FAILED = "FAILED"

VALID_APPLICATION_STATUSES: tuple[str, ...] = (
    APPLICATION_STATUS_ASSIGNED_ONLY,
    APPLICATION_STATUS_APPLIED,
    APPLICATION_STATUS_PARTIAL,
    APPLICATION_STATUS_FAILED,
)

# ---------------------------------------------------------------------------
# Sensor provenance sources (Phase 5A.3.2-E)
# ---------------------------------------------------------------------------
SENSOR_SOURCE_MANUAL = "MANUAL"
SENSOR_SOURCE_TEMPLATE = "TEMPLATE"
SENSOR_SOURCE_ENROLLMENT = "ENROLLMENT"

VALID_SENSOR_SOURCES: tuple[str, ...] = (
    SENSOR_SOURCE_MANUAL,
    SENSOR_SOURCE_TEMPLATE,
    SENSOR_SOURCE_ENROLLMENT,
)

# ---------------------------------------------------------------------------
# Inheritance plan change classifications (Phase 5A.3.2-E)
# ---------------------------------------------------------------------------
CHANGE_CREATE = "CREATE"
CHANGE_UNCHANGED = "UNCHANGED"
CHANGE_PRESERVE = "PRESERVE"
CHANGE_REVIEW = "REVIEW"
CHANGE_CONFLICT = "CONFLICT"
CHANGE_BLOCKED = "BLOCKED"

# ---------------------------------------------------------------------------
# Upgrade / Rollback classifications & snapshot types (Phase 5A.3.2-F)
# ---------------------------------------------------------------------------
UPGRADE_CHANGE_ADDED = "ADDED"
UPGRADE_CHANGE_UNCHANGED = "UNCHANGED"
UPGRADE_CHANGE_MODIFIED = "MODIFIED"
UPGRADE_CHANGE_REMOVED = "REMOVED"
UPGRADE_CHANGE_CONFLICT = "CONFLICT"
UPGRADE_CHANGE_CUSTOM = "CUSTOM"

SNAPSHOT_TYPE_PRE_UPGRADE = "PRE_UPGRADE"
SNAPSHOT_TYPE_PRE_ROLLBACK = "PRE_ROLLBACK"
SNAPSHOT_TYPE_MANUAL = "MANUAL"

VALID_SNAPSHOT_TYPES: tuple[str, ...] = (
    SNAPSHOT_TYPE_PRE_UPGRADE,
    SNAPSHOT_TYPE_PRE_ROLLBACK,
    SNAPSHOT_TYPE_MANUAL,
)

# ---------------------------------------------------------------------------
# Reused platform classifications & protocol vocabularies
# ---------------------------------------------------------------------------
VALID_DEVICE_CATEGORIES: tuple[str, ...] = tuple(sorted(DEVICE_CATEGORIES_SET))
VALID_CONNECTIVITY_PROTOCOLS: tuple[str, ...] = tuple(sorted(CONNECTIVITY_PROTOCOLS_SET))
VALID_GATEWAY_TRANSPORTS: tuple[str, ...] = tuple(sorted(GATEWAY_TRANSPORTS_SET))
VALID_MANAGEMENT_METHODS: tuple[str, ...] = tuple(sorted(MANAGEMENT_METHODS_SET))
VALID_SENSOR_DATA_TYPES: tuple[str, ...] = tuple(item.value for item in DataType)

# ---------------------------------------------------------------------------
# Configuration boundary — forbidden keys in template JSON snapshots
# ---------------------------------------------------------------------------
# Templates store reusable blueprints only. Deployment-specific addresses,
# serial numbers, UUIDs, and authentication secrets MUST NEVER be stored in
# template definitions (enforced by Phase C validators/services).
FORBIDDEN_TEMPLATE_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "mqtt_password",
        "mqtt_secret",
        "secret",
        "enrollment_secret",
        "enrollment_token",
        "private_key",
        "tls_private_key",
        "client_key",
        "ssh_key",
        "passphrase",
        "api_key",
        "apikey",
        "x_api_key",
        "client_secret",
        "access_token",
        "refresh_token",
        "auth_token",
        "bearer_token",
        "authorization",
        "raw_token",
        "ssh_password",
        "credential",
        "credentials",
        "device_key",
        "device_secret",
        "device_id",
        "device_uuid",
        "external_device_id",
        "gateway_id",
        "host",
        "hostname",
        "broker_host",
        "ip",
        "ip_address",
        "ipv4",
        "ipv6",
        "endpoint_url",
        "base_url",
        "serial_number",
        "serial",
        "mac_address",
        "mac",
        "telemetry_history",
    }
)

# Secret keys forbidden EVERYWHERE, including inside metadata_schema_json property definitions.
FORBIDDEN_SECRET_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "mqtt_password",
        "mqtt_secret",
        "secret",
        "enrollment_secret",
        "enrollment_token",
        "private_key",
        "tls_private_key",
        "client_key",
        "ssh_key",
        "passphrase",
        "api_key",
        "apikey",
        "x_api_key",
        "client_secret",
        "access_token",
        "refresh_token",
        "auth_token",
        "bearer_token",
        "authorization",
        "raw_token",
        "token",
        "ssh_password",
        "credential",
        "credentials",
        "device_key",
        "device_secret",
    }
)

# Deployment identity keys forbidden as concrete values/keys in config snapshots,
# but PERMITTED as schema property names (without concrete values) in metadata_schema_json.
METADATA_SCHEMA_IDENTITY_PROPERTY_NAMES: frozenset[str] = frozenset(
    {
        "serial_number",
        "serial",
        "mac_address",
        "mac",
        "ip_address",
        "ip",
        "ipv4",
        "ipv6",
        "hostname",
        "host",
        "device_uuid",
        "external_device_id",
    }
)

# ---------------------------------------------------------------------------
# Audit log module & actions (Phase 5A.3.2-C)
# ---------------------------------------------------------------------------
AUDIT_MODULE_DEVICE_TEMPLATES = "DeviceTemplates"

AUDIT_TEMPLATE_CREATED = "TEMPLATE_CREATED"
AUDIT_TEMPLATE_UPDATED = "TEMPLATE_UPDATED"
AUDIT_TEMPLATE_DUPLICATED = "TEMPLATE_DUPLICATED"
AUDIT_TEMPLATE_ARCHIVED = "TEMPLATE_ARCHIVED"
AUDIT_TEMPLATE_VERSION_CREATED = "TEMPLATE_VERSION_CREATED"
AUDIT_TEMPLATE_VERSION_PUBLISHED = "TEMPLATE_VERSION_PUBLISHED"
AUDIT_TEMPLATE_VERSION_DEPRECATED = "TEMPLATE_VERSION_DEPRECATED"
AUDIT_TEMPLATE_SENSOR_CREATED = "TEMPLATE_SENSOR_CREATED"
AUDIT_TEMPLATE_SENSOR_UPDATED = "TEMPLATE_SENSOR_UPDATED"
AUDIT_TEMPLATE_SENSOR_REMOVED = "TEMPLATE_SENSOR_REMOVED"
AUDIT_TEMPLATE_ASSIGNED = "TEMPLATE_ASSIGNED"
AUDIT_TEMPLATE_ASSIGNMENT_SUPERSEDED = "TEMPLATE_ASSIGNMENT_SUPERSEDED"
AUDIT_DEVICE_CREATED_FROM_TEMPLATE = "DEVICE_CREATED_FROM_TEMPLATE"
AUDIT_TEMPLATE_CONFIGURATION_APPLIED = "TEMPLATE_CONFIGURATION_APPLIED"
AUDIT_TEMPLATE_SENSORS_INSTANTIATED = "TEMPLATE_SENSORS_INSTANTIATED"
AUDIT_TEMPLATE_PROTOCOL_DEFAULTS_APPLIED = "TEMPLATE_PROTOCOL_DEFAULTS_APPLIED"
AUDIT_TEMPLATE_CAPABILITIES_APPLIED = "TEMPLATE_CAPABILITIES_APPLIED"
AUDIT_TEMPLATE_SNAPSHOT_CREATED = "TEMPLATE_SNAPSHOT_CREATED"
AUDIT_TEMPLATE_UPGRADE_APPLIED = "TEMPLATE_UPGRADE_APPLIED"
AUDIT_TEMPLATE_ROLLBACK_APPLIED = "TEMPLATE_ROLLBACK_APPLIED"
AUDIT_TEMPLATE_SENSOR_DEACTIVATED = "TEMPLATE_SENSOR_DEACTIVATED"
AUDIT_TEMPLATE_SENSOR_REACTIVATED = "TEMPLATE_SENSOR_REACTIVATED"
AUDIT_DEVICE_SENSOR_UPDATED_BY_TEMPLATE = "DEVICE_SENSOR_UPDATED_BY_TEMPLATE"

TEMPLATE_AUDIT_ACTIONS: tuple[str, ...] = (
    AUDIT_TEMPLATE_CREATED,
    AUDIT_TEMPLATE_UPDATED,
    AUDIT_TEMPLATE_DUPLICATED,
    AUDIT_TEMPLATE_ARCHIVED,
    AUDIT_TEMPLATE_VERSION_CREATED,
    AUDIT_TEMPLATE_VERSION_PUBLISHED,
    AUDIT_TEMPLATE_VERSION_DEPRECATED,
    AUDIT_TEMPLATE_SENSOR_CREATED,
    AUDIT_TEMPLATE_SENSOR_UPDATED,
    AUDIT_TEMPLATE_SENSOR_REMOVED,
    AUDIT_TEMPLATE_ASSIGNED,
    AUDIT_TEMPLATE_ASSIGNMENT_SUPERSEDED,
    AUDIT_DEVICE_CREATED_FROM_TEMPLATE,
    AUDIT_TEMPLATE_CONFIGURATION_APPLIED,
    AUDIT_TEMPLATE_SENSORS_INSTANTIATED,
    AUDIT_TEMPLATE_PROTOCOL_DEFAULTS_APPLIED,
    AUDIT_TEMPLATE_CAPABILITIES_APPLIED,
    AUDIT_TEMPLATE_SNAPSHOT_CREATED,
    AUDIT_TEMPLATE_UPGRADE_APPLIED,
    AUDIT_TEMPLATE_ROLLBACK_APPLIED,
    AUDIT_TEMPLATE_SENSOR_DEACTIVATED,
    AUDIT_TEMPLATE_SENSOR_REACTIVATED,
    AUDIT_DEVICE_SENSOR_UPDATED_BY_TEMPLATE,
)

# ---------------------------------------------------------------------------
# Timestamp semantics
# ---------------------------------------------------------------------------
# All DateTime columns in this module store UTC timestamps. Phase C API
# response schemas serialize timestamps with explicit UTC offset (+00:00)
# or trailing 'Z' so browser clients interpret instants unambiguously.
UTC_STORAGE_POLICY = "UTC"

# ---------------------------------------------------------------------------
# Deployment-separated field names surfaced in preview responses
# ---------------------------------------------------------------------------
DEPLOYMENT_SEPARATED_FIELDS: tuple[str, ...] = (
    "host",
    "ip_address",
    "gateway_id",
    "actual_unit_id",
    "serial_number",
    "mac_address",
    "device_id",
    "credentials",
)
