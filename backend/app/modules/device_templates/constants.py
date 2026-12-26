"""
app/modules/device_templates/constants.py

Domain constants, lifecycle enumerations, and configuration boundary rules
for reusable device templates (Phase 5A.3.2-B).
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
        "mqtt_password",
        "secret",
        "enrollment_secret",
        "enrollment_token",
        "private_key",
        "tls_private_key",
        "passphrase",
        "api_key",
        "client_secret",
        "access_token",
        "refresh_token",
        "ssh_password",
        "device_uuid",
        "ip_address",
        "serial_number",
        "mac_address",
        "telemetry_history",
    }
)

# ---------------------------------------------------------------------------
# Timestamp semantics
# ---------------------------------------------------------------------------
# All DateTime columns in this module store UTC timestamps. Future Phase C API
# response schemas MUST serialize timestamps with explicit UTC offset (+00:00)
# or trailing 'Z' so browser clients interpret instants unambiguously.
UTC_STORAGE_POLICY = "UTC"
