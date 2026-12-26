"""
app/modules/device_provisioning/security/enrollment_tokens.py

Cryptographic generation, HMAC-SHA256 hashing, and parsing helpers for
Phase 5A.3.1 device enrollment tokens.

Token format (mirrors DeviceCredential `liot_dvc_`):
    liot_enr_<token_id>.<secret>

Only `token_id` and the domain-separated HMAC-SHA256 digest of `secret`
are persisted in the database. Raw tokens and secrets are NEVER stored.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from app.config.settings import settings

ENROLLMENT_TOKEN_PREFIX = "liot_enr"
_DOMAIN_LABEL = "enrollment-token:"


def _effective_pepper() -> str:
    return settings.enrollment_token_pepper or settings.device_credential_pepper


def generate_enrollment_token_id() -> str:
    """Public lookup identifier (NOT secret)."""
    return secrets.token_urlsafe(12)


def generate_enrollment_secret() -> str:
    """Cryptographically secure 256-bit enrollment secret."""
    return secrets.token_urlsafe(32)


def hash_enrollment_secret(secret: str) -> str:
    """Produce a domain-separated HMAC-SHA256 digest of the enrollment secret."""
    message = f"{_DOMAIN_LABEL}{secret}".encode("utf-8")
    return hmac.new(
        _effective_pepper().encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()


def verify_enrollment_secret(secret: str, expected_hash: str) -> bool:
    """Constant-time verification of an enrollment secret against its stored digest."""
    calculated_hash = hash_enrollment_secret(secret)
    return hmac.compare_digest(calculated_hash, expected_hash)


def build_enrollment_token(token_id: str, secret: str) -> str:
    """Assemble the full enrollment token returned once to the issuing administrator."""
    return f"{ENROLLMENT_TOKEN_PREFIX}_{token_id}.{secret}"


def parse_enrollment_token(raw_token: str) -> tuple[str, str]:
    """
    Parse `liot_enr_<token_id>.<secret>` into `(token_id, secret)`.

    Raises ValueError on any format violation.
    """
    if not raw_token or not isinstance(raw_token, str):
        raise ValueError("Invalid enrollment token format.")

    expected_prefix = f"{ENROLLMENT_TOKEN_PREFIX}_"
    if not raw_token.startswith(expected_prefix):
        raise ValueError("Invalid enrollment token format.")

    remainder = raw_token[len(expected_prefix):]
    try:
        token_id, secret = remainder.split(".", 1)
    except ValueError as exc:
        raise ValueError("Invalid enrollment token format.") from exc

    if not token_id or not secret or len(token_id) > 32:
        raise ValueError("Invalid enrollment token format.")

    return token_id, secret
