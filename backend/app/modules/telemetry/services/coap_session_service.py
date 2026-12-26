"""
app/modules/telemetry/services/coap_session_service.py

Manages ephemeral, device-scoped CoAP sessions bootstrapped over HTTPS
so reusable device credentials (X-Device-Key) are NEVER transmitted over
unprotected UDP CoAP transport.

Supports two cryptographic verification modes over UDP using the HTTPS-issued
32-byte session_key:
  1. hmac-sha256: Signed envelope with timestamp skew & Redis anti-replay nonce
  2. aes-256-gcm: Authenticated encrypted (AEAD) envelope with AAD + anti-replay nonce
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import importlib.util
import json
import logging
import secrets
import time
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.database.redis import get_redis_client
from app.modules.devices.models.device import Device
from app.modules.gateways.services.connection_verifier import record_gateway_auth_failure

logger = logging.getLogger(__name__)

COAP_SESSION_TTL_SECONDS = 3600
COAP_MAX_CLOCK_SKEW_SECONDS = 300
COAP_NONCE_TTL_SECONDS = 600
COAP_MAX_PAYLOAD_BYTES = 65536
COAP_SESSION_PREFIX = "localiot:coap:session:"
COAP_NONCE_PREFIX = "localiot:coap:nonce:"

FORBIDDEN_UDP_CREDENTIAL_KEYS = {
    "api_key",
    "x_device_key",
    "x-device-key",
    "device_key",
    "password",
    "secret",
    "raw_token",
}


class CoapAuthError(Exception):
    def __init__(self, code_name: str, message: str, *, device_id: str | None = None, gateway_id: str | None = None):
        super().__init__(message)
        self.code_name = code_name  # "UNAUTHORIZED" | "FORBIDDEN" | "BAD_REQUEST"
        self.message = message
        self.device_id = device_id
        self.gateway_id = gateway_id


def is_dtls_supported() -> bool:
    try:
        return importlib.util.find_spec("DTLSSocket") is not None
    except Exception:
        return False


def _b64url_decode(val: str) -> bytes:
    padded = val + "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _contains_reusable_credential(obj: Any) -> bool:
    if isinstance(obj, dict):
        for k, v in obj.items():
            lowered = str(k).strip().lower()
            if lowered in FORBIDDEN_UDP_CREDENTIAL_KEYS:
                return True
            if isinstance(v, str) and "liot_dvc_" in v:
                return True
            if _contains_reusable_credential(v):
                return True
    elif isinstance(obj, list):
        return any(_contains_reusable_credential(item) for item in obj)
    elif isinstance(obj, str):
        if "liot_dvc_" in obj:
            return True
    return False


@dataclass
class CoapSessionInfo:
    session_id: str
    session_key: str
    device_id: str
    gateway_id: str
    expires_in: int
    expires_at: datetime


class CoapSessionService:
    @staticmethod
    def issue_session(device: Device) -> CoapSessionInfo:
        session_id = f"coapsess_{secrets.token_urlsafe(12)}"
        raw_key = secrets.token_bytes(32)
        session_key = base64.urlsafe_b64encode(raw_key).decode("ascii")
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=COAP_SESSION_TTL_SECONDS)

        record = {
            "session_id": session_id,
            "session_key": session_key,
            "device_id": str(device.id),
            "gateway_id": str(device.gateway_id),
            "created_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
        }
        r = get_redis_client()
        r.setex(f"{COAP_SESSION_PREFIX}{session_id}", COAP_SESSION_TTL_SECONDS, json.dumps(record))

        return CoapSessionInfo(
            session_id=session_id,
            session_key=session_key,
            device_id=str(device.id),
            gateway_id=str(device.gateway_id),
            expires_in=COAP_SESSION_TTL_SECONDS,
            expires_at=expires_at,
        )

    @staticmethod
    def get_session(session_id: str) -> dict[str, Any] | None:
        if not session_id:
            return None
        r = get_redis_client()
        raw = r.get(f"{COAP_SESSION_PREFIX}{session_id}")
        if not raw:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    @classmethod
    def verify_and_unwrap(
        cls,
        raw_bytes: bytes,
        *,
        is_dtls: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if not raw_bytes or len(raw_bytes) > COAP_MAX_PAYLOAD_BYTES:
            raise CoapAuthError("BAD_REQUEST", "CoAP payload is empty or exceeds size limit.")

        try:
            envelope = json.loads(raw_bytes.decode("utf-8"))
        except Exception as exc:
            raise CoapAuthError("BAD_REQUEST", f"Malformed CoAP JSON payload: {exc}") from exc

        if not isinstance(envelope, dict):
            raise CoapAuthError("BAD_REQUEST", "CoAP payload must be a JSON object.")

        if not is_dtls and _contains_reusable_credential(envelope):
            raise CoapAuthError(
                "FORBIDDEN",
                "Reusable device credentials must not be sent over unprotected UDP; obtain a CoAP session via HTTPS /coap-session.",
            )

        session_id = envelope.get("session_id")
        ts_val = envelope.get("ts")
        nonce = envelope.get("nonce")

        if not isinstance(session_id, str) or not session_id.strip():
            raise CoapAuthError("UNAUTHORIZED", "Missing CoAP session_id.")
        session_id = session_id.strip()

        session_data = cls.get_session(session_id)
        if not session_data:
            raise CoapAuthError("UNAUTHORIZED", "Invalid or expired CoAP session.")

        device_id = session_data.get("device_id")
        gateway_id = session_data.get("gateway_id")

        if ts_val is None or not isinstance(ts_val, (int, float)) or isinstance(ts_val, bool):
            raise CoapAuthError("UNAUTHORIZED", "Missing or invalid CoAP request timestamp 'ts'.", device_id=device_id, gateway_id=gateway_id)

        if abs(time.time() - float(ts_val)) > COAP_MAX_CLOCK_SKEW_SECONDS:
            raise CoapAuthError("UNAUTHORIZED", "CoAP request timestamp outside allowed clock skew window.", device_id=device_id, gateway_id=gateway_id)

        if not isinstance(nonce, str) or not (4 <= len(nonce.strip()) <= 128):
            raise CoapAuthError("UNAUTHORIZED", "Missing or invalid CoAP request nonce.", device_id=device_id, gateway_id=gateway_id)
        nonce = nonce.strip()

        try:
            key_bytes = _b64url_decode(session_data["session_key"])
        except Exception as exc:
            raise CoapAuthError("UNAUTHORIZED", "Corrupted CoAP session key.", device_id=device_id, gateway_id=gateway_id) from exc

        inner_payload: dict[str, Any]
        aad_prefix = f"{session_id}.{ts_val}.{nonce}"

        if "ciphertext" in envelope and "iv" in envelope:
            # AES-256-GCM AEAD mode
            try:
                iv = _b64url_decode(str(envelope["iv"]))
                ct = _b64url_decode(str(envelope["ciphertext"]))
                plaintext = AESGCM(key_bytes).decrypt(iv, ct, aad_prefix.encode("utf-8"))
                inner_payload = json.loads(plaintext.decode("utf-8"))
            except Exception as exc:
                if gateway_id:
                    try:
                        record_gateway_auth_failure(gateway_id, "COAP", reason="CoAP AEAD decryption/authentication failed.", device_id=device_id)
                    except Exception:
                        pass
                raise CoapAuthError("UNAUTHORIZED", "CoAP AEAD signature/decryption verification failed.", device_id=device_id, gateway_id=gateway_id) from exc
        elif "sig" in envelope and "payload" in envelope:
            # HMAC-SHA256 mode
            raw_inner = envelope["payload"]
            if isinstance(raw_inner, str):
                payload_str = raw_inner
                try:
                    inner_payload = json.loads(raw_inner)
                except Exception as exc:
                    raise CoapAuthError("BAD_REQUEST", f"Malformed inner JSON payload: {exc}", device_id=device_id, gateway_id=gateway_id) from exc
            elif isinstance(raw_inner, dict):
                payload_str = json.dumps(raw_inner, separators=(",", ":"), sort_keys=True)
                inner_payload = raw_inner
            else:
                raise CoapAuthError("BAD_REQUEST", "CoAP 'payload' must be a JSON string or object.", device_id=device_id, gateway_id=gateway_id)

            canonical = f"{aad_prefix}.{payload_str}".encode("utf-8")
            expected_sig = hmac.new(key_bytes, canonical, hashlib.sha256).hexdigest()
            provided_sig = str(envelope.get("sig") or "").strip().lower()
            if not provided_sig or not hmac.compare_digest(expected_sig, provided_sig):
                if gateway_id:
                    try:
                        record_gateway_auth_failure(gateway_id, "COAP", reason="CoAP HMAC signature mismatch.", device_id=device_id)
                    except Exception:
                        pass
                raise CoapAuthError("UNAUTHORIZED", "Invalid CoAP HMAC signature.", device_id=device_id, gateway_id=gateway_id)
        else:
            raise CoapAuthError("UNAUTHORIZED", "CoAP request must include HMAC ('payload'+'sig') or AEAD ('iv'+'ciphertext') authentication.", device_id=device_id, gateway_id=gateway_id)

        if not isinstance(inner_payload, dict):
            raise CoapAuthError("BAD_REQUEST", "Inner CoAP payload must be a JSON object.", device_id=device_id, gateway_id=gateway_id)

        if not is_dtls and _contains_reusable_credential(inner_payload):
            raise CoapAuthError(
                "FORBIDDEN",
                "Reusable device credentials must not be sent inside CoAP UDP payloads.",
                device_id=device_id,
                gateway_id=gateway_id,
            )

        # Anti-replay nonce check
        r = get_redis_client()
        nonce_key = f"{COAP_NONCE_PREFIX}{session_id}:{nonce}"
        acquired = r.set(nonce_key, "1", nx=True, ex=COAP_NONCE_TTL_SECONDS)
        if acquired is None or acquired is False:
            raise CoapAuthError("UNAUTHORIZED", "CoAP replay nonce rejected.", device_id=device_id, gateway_id=gateway_id)

        return session_data, inner_payload
