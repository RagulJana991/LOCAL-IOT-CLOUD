"""
app/modules/device_templates/validators/security.py

Configuration security boundary validators for reusable device templates.

Blocks secrets, credentials, private keys, enrollment tokens, concrete IP
addresses, device UUIDs, and embedded serial numbers while allowing metadata
JSON Schema field definitions (e.g. describing a future `serial_number` field
without storing any concrete serial number value).

Error messages never echo sensitive values.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Any

from app.modules.device_templates.constants import (
    FORBIDDEN_SECRET_KEYS,
    FORBIDDEN_TEMPLATE_KEYS,
    METADATA_SCHEMA_IDENTITY_PROPERTY_NAMES,
)

_SECRET_SUBSTRINGS: tuple[str, ...] = (
    "password",
    "passwd",
    "private_key",
    "client_secret",
    "mqtt_secret",
    "device_secret",
    "api_key",
    "apikey",
    "auth_token",
    "access_token",
    "refresh_token",
    "bearer_token",
    "enrollment_token",
    "enrollment_secret",
    "passphrase",
    "credential",
)

_PEM_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----", re.IGNORECASE)
_ENROLLMENT_TOKEN_RE = re.compile(r"\bliot_enr_[A-Za-z0-9_-]+")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_BEARER_VALUE_RE = re.compile(r"^\s*Bearer\s+\S{8,}", re.IGNORECASE)
_IPV4_RE = re.compile(r"(?<![A-Za-z0-9.])(?:\d{1,3}\.){3}\d{1,3}(?![A-Za-z0-9.])")
_MAC_RE = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

_ALLOWED_SCHEMA_ROOT_KEYS: frozenset[str] = frozenset(
    {
        "$schema",
        "$id",
        "title",
        "description",
        "type",
        "properties",
        "required",
        "additionalProperties",
    }
)

_ALLOWED_SCHEMA_PROPERTY_KEYS: frozenset[str] = frozenset(
    {
        "type",
        "title",
        "description",
        "format",
        "pattern",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "items",
        "properties",
        "required",
        "additionalProperties",
        "minItems",
        "maxItems",
        "uniqueItems",
        "enum",
        "default",
        "const",
        "examples",
    }
)

_CONCRETE_VALUE_KEYS: frozenset[str] = frozenset({"default", "const", "enum", "examples"})


def _normalize_key(key: Any) -> str:
    return str(key).strip().lower().replace("-", "_").replace(" ", "_")


def is_secret_key(key: Any) -> bool:
    norm = _normalize_key(key)
    if norm in FORBIDDEN_SECRET_KEYS:
        return True
    return any(tok in norm for tok in _SECRET_SUBSTRINGS)


def is_forbidden_template_key(key: Any) -> bool:
    norm = _normalize_key(key)
    if norm in FORBIDDEN_TEMPLATE_KEYS or is_secret_key(norm):
        return True
    return False


def _contains_ip_literal(text: str) -> bool:
    for match in _IPV4_RE.findall(text):
        try:
            ipaddress.IPv4Address(match)
            return True
        except ValueError:
            continue
    candidate = text.strip()
    if ":" in candidate and len(candidate) >= 3:
        try:
            ipaddress.IPv6Address(candidate)
            return True
        except ValueError:
            pass
    return False


def assert_safe_string_value(value: str, *, field_path: str, allow_placeholders: bool = True) -> None:
    if _PEM_PRIVATE_KEY_RE.search(value):
        raise ValueError(f"Private key material is forbidden in '{field_path}'.")
    if _ENROLLMENT_TOKEN_RE.search(value):
        raise ValueError(f"Enrollment token material is forbidden in '{field_path}'.")
    if _JWT_RE.search(value):
        raise ValueError(f"Authentication token material is forbidden in '{field_path}'.")
    if _BEARER_VALUE_RE.match(value):
        raise ValueError(f"Bearer token material is forbidden in '{field_path}'.")
    if _contains_ip_literal(value):
        raise ValueError(
            f"Concrete IP addresses are forbidden in reusable template field '{field_path}'."
        )
    if _MAC_RE.search(value):
        raise ValueError(
            f"Concrete MAC addresses are forbidden in reusable template field '{field_path}'."
        )
    if not allow_placeholders and _UUID_RE.match(value.strip()):
        raise ValueError(
            f"Device-specific UUID values are forbidden in reusable template field '{field_path}'."
        )


def assert_no_forbidden_template_data(
    data: Any,
    *,
    path: str = "",
    check_uuid_values: bool = False,
) -> None:
    """Recursively reject forbidden keys and sensitive/deployment-specific values."""
    if isinstance(data, dict):
        for raw_key, value in data.items():
            full_path = f"{path}.{raw_key}" if path else str(raw_key)
            if is_secret_key(raw_key):
                raise ValueError(
                    f"Forbidden secret or credential field '{full_path}' is not allowed in templates."
                )
            if is_forbidden_template_key(raw_key):
                raise ValueError(
                    f"Forbidden deployment-specific or identity field '{full_path}' is not allowed in templates."
                )
            assert_no_forbidden_template_data(
                value,
                path=full_path,
                check_uuid_values=check_uuid_values,
            )
    elif isinstance(data, list):
        for idx, item in enumerate(data):
            assert_no_forbidden_template_data(
                item,
                path=f"{path}[{idx}]",
                check_uuid_values=check_uuid_values,
            )
    elif isinstance(data, str):
        assert_safe_string_value(
            data,
            field_path=path or "value",
            allow_placeholders=not check_uuid_values,
        )


def _validate_schema_property(prop_name: str, spec: Any, *, path: str) -> None:
    norm_name = _normalize_key(prop_name)
    if is_secret_key(norm_name):
        raise ValueError(
            f"Secret or credential property '{path}' is not allowed in template metadata_schema."
        )
    if not isinstance(spec, dict):
        raise ValueError(f"metadata_schema property '{path}' must be a JSON object.")

    unexpected = set(spec.keys()) - _ALLOWED_SCHEMA_PROPERTY_KEYS
    if unexpected:
        raise ValueError(
            f"Unexpected keyword(s) in metadata_schema property '{path}': {', '.join(sorted(unexpected))}."
        )

    is_identity_field = norm_name in METADATA_SCHEMA_IDENTITY_PROPERTY_NAMES
    if is_identity_field:
        embedded = set(spec.keys()) & _CONCRETE_VALUE_KEYS
        if embedded:
            raise ValueError(
                f"metadata_schema property '{path}' defines an identity field and cannot embed "
                f"concrete value keyword(s): {', '.join(sorted(embedded))}."
            )

    for k, v in spec.items():
        child_path = f"{path}.{k}"
        if k == "properties":
            if not isinstance(v, dict):
                raise ValueError(f"'{child_path}' must be an object.")
            for sub_name, sub_spec in v.items():
                _validate_schema_property(sub_name, sub_spec, path=f"{child_path}.{sub_name}")
        elif k == "items":
            if isinstance(v, dict):
                _validate_schema_property("item", v, path=child_path)
            else:
                raise ValueError(f"'{child_path}' must be a JSON object.")
        elif k == "required":
            if not isinstance(v, list) or not all(isinstance(i, str) for i in v):
                raise ValueError(f"'{child_path}' must be a list of strings.")
            for req_name in v:
                if is_secret_key(req_name):
                    raise ValueError(
                        f"Secret field '{req_name}' is not allowed in '{child_path}'."
                    )
        elif k == "enum":
            if not isinstance(v, list):
                raise ValueError(f"'{child_path}' must be a list.")
            for item in v:
                if isinstance(item, str):
                    assert_safe_string_value(item, field_path=child_path)
        elif k == "examples":
            if not isinstance(v, list):
                raise ValueError(f"'{child_path}' must be a list.")
            for item in v:
                if isinstance(item, str):
                    assert_safe_string_value(item, field_path=child_path)
        elif isinstance(v, str):
            assert_safe_string_value(v, field_path=child_path)
        elif isinstance(v, (dict, list)):
            assert_no_forbidden_template_data(v, path=child_path)


def validate_metadata_schema(schema: dict[str, Any] | None) -> dict[str, Any] | None:
    """
    Validate an explicit, safe JSON Schema subset for deployment metadata.

    Allows defining metadata field names such as `serial_number` without
    embedding concrete serial numbers, IP addresses, or secrets.
    """
    if schema is None:
        return None
    if not isinstance(schema, dict):
        raise ValueError("metadata_schema must be a JSON object.")

    unexpected = set(schema.keys()) - _ALLOWED_SCHEMA_ROOT_KEYS
    if unexpected:
        raise ValueError(
            f"Unexpected top-level metadata_schema field(s): {', '.join(sorted(unexpected))}."
        )

    schema_type = schema.get("type", "object")
    if schema_type != "object":
        raise ValueError("metadata_schema root 'type' must be 'object'.")

    for text_key in ("$schema", "$id", "title", "description"):
        val = schema.get(text_key)
        if val is not None:
            if not isinstance(val, str):
                raise ValueError(f"metadata_schema.{text_key} must be a string.")
            assert_safe_string_value(val, field_path=f"metadata_schema.{text_key}")

    if "additionalProperties" in schema and not isinstance(schema["additionalProperties"], bool):
        raise ValueError("metadata_schema.additionalProperties must be a boolean.")

    properties = schema.get("properties")
    if properties is not None:
        if not isinstance(properties, dict):
            raise ValueError("metadata_schema.properties must be an object.")
        for prop_name, prop_spec in properties.items():
            _validate_schema_property(
                prop_name,
                prop_spec,
                path=f"metadata_schema.properties.{prop_name}",
            )

    required = schema.get("required")
    if required is not None:
        if not isinstance(required, list) or not all(isinstance(r, str) for r in required):
            raise ValueError("metadata_schema.required must be a list of strings.")
        for req_name in required:
            if is_secret_key(req_name):
                raise ValueError(
                    f"Secret field '{req_name}' is not allowed in metadata_schema.required."
                )
            if properties is not None and req_name not in properties:
                raise ValueError(
                    f"metadata_schema.required entry '{req_name}' must exist in properties."
                )

    return schema


def sanitize_audit_details(details: dict[str, Any] | None) -> dict[str, Any]:
    """Defensively remove any secret-like keys before persisting audit details."""
    if not details:
        return {}

    def _clean(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                str(k): _clean(v)
                for k, v in value.items()
                if not is_secret_key(k)
            }
        if isinstance(value, list):
            return [_clean(i) for i in value]
        return value

    return _clean(details)
