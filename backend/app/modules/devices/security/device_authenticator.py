from datetime import datetime, timedelta, timezone
import logging

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.modules.devices.models.device import Device
from app.modules.devices.repositories.device_credential_repository import (
    DeviceCredentialRepository,
)
from app.modules.devices.security.device_credentials import (
    parse_device_key,
    verify_device_secret,
)
from app.modules.gateways.services.connection_verifier import record_gateway_auth_failure

logger = logging.getLogger(__name__)

INVALID_DEVICE_CREDENTIAL = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid device credentials.",
)

ACTIVE_DEVICE_STATUSES = {"ACTIVE", "TRIAL"}


def _safe_record_auth_failure(
    gateway_id: str | None,
    protocol: str,
    *,
    reason: str,
    device_id: str | None = None,
) -> None:
    if gateway_id:
        try:
            record_gateway_auth_failure(
                gateway_id,
                protocol,
                reason=reason,
                device_id=device_id,
            )
        except Exception as exc:
            logger.debug(f"Could not record auth failure for gateway {gateway_id}: {exc}")
    if device_id:
        try:
            from app.modules.telemetry.services.telemetry_ingest_service import TelemetryIngestService
            TelemetryIngestService.record_device_error(
                device_id,
                source=protocol,
                error=reason,
                gateway_id=gateway_id,
                is_auth_error=False,
            )
        except Exception:
            pass


class DeviceAuthenticator:

    def __init__(
        self,
        repository: DeviceCredentialRepository | None = None,
    ):
        self.repository = (
            repository
            or DeviceCredentialRepository()
        )

    def authenticate(
        self,
        db: Session,
        raw_api_key: str,
        *,
        protocol: str = "HTTP",
    ) -> Device:

        try:
            key_id, secret = parse_device_key(
                raw_api_key
            )
        except ValueError:
            raise INVALID_DEVICE_CREDENTIAL

        credential = self.repository.get_by_key_id(
            db,
            key_id,
        )

        if credential is None:
            raise INVALID_DEVICE_CREDENTIAL

        device = credential.device
        gateway_id = str(device.gateway_id) if device is not None and device.gateway_id else None
        device_id = str(device.id) if device is not None else str(credential.device_id)

        if credential.revoked_at is not None or not credential.is_active:
            _safe_record_auth_failure(
                gateway_id,
                protocol,
                reason="Device credential has been revoked or deactivated.",
                device_id=device_id,
            )
            raise INVALID_DEVICE_CREDENTIAL

        now = datetime.now(timezone.utc)

        if credential.expires_at is not None:
            expires = credential.expires_at
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            if expires <= now:
                _safe_record_auth_failure(
                    gateway_id,
                    protocol,
                    reason="Device credential has expired.",
                    device_id=device_id,
                )
                raise INVALID_DEVICE_CREDENTIAL

        if not verify_device_secret(
            secret,
            credential.secret_hash,
        ):
            _safe_record_auth_failure(
                gateway_id,
                protocol,
                reason="Device credential secret mismatch.",
                device_id=device_id,
            )
            raise INVALID_DEVICE_CREDENTIAL

        if device is None:
            raise INVALID_DEVICE_CREDENTIAL

        if not device.is_active or (device.status or "").upper() not in ACTIVE_DEVICE_STATUSES:
            _safe_record_auth_failure(
                gateway_id,
                protocol,
                reason=f"Device is inactive or disabled (status={device.status}).",
                device_id=device_id,
            )
            raise INVALID_DEVICE_CREDENTIAL

        # Throttle updating last_used_at to at most once every 5 minutes
        # to prevent heavy database write amplification on high-frequency telemetry.
        last_used = credential.last_used_at
        if last_used is not None and last_used.tzinfo is None:
            last_used = last_used.replace(tzinfo=timezone.utc)

        should_update_last_used = (
            last_used is None
            or last_used < now - timedelta(minutes=5)
        )

        if should_update_last_used:
            credential.last_used_at = now
            self.repository.save(
                db,
                credential,
            )

        return device
