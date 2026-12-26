"""
app/modules/telemetry/services/websocket_ticket_service.py

Service to issue and consume short-lived one-time WebSocket authentication tickets stored in Redis.
"""

import json
import secrets

from app.database.redis import get_redis_client

TICKET_TTL_SECONDS = 30
TICKET_PREFIX = "telemetry:ws-ticket:"
DEVICE_TICKET_PREFIX = "telemetry:device-ws-ticket:"


class WebSocketTicketService:

    @staticmethod
    def create(
        *,
        user_id: str,
        sensor_id: str,
    ) -> str:
        """
        Generates a secure random ticket and stores it in Redis with a 30-second TTL.
        """
        redis = get_redis_client()
        ticket = secrets.token_urlsafe(32)

        payload = {
            "user_id": user_id,
            "sensor_id": sensor_id,
        }

        redis.set(
            f"{TICKET_PREFIX}{ticket}",
            json.dumps(payload),
            ex=TICKET_TTL_SECONDS,
        )

        return ticket

    @staticmethod
    def consume(ticket: str) -> dict | None:
        """
        Atomically fetches and deletes the ticket from Redis.
        Returns the ticket payload if valid, or None if expired/invalid/reused.
        """
        if not ticket:
            return None

        redis = get_redis_client()
        key = f"{TICKET_PREFIX}{ticket}"

        pipe = redis.pipeline()
        pipe.get(key)
        pipe.delete(key)
        results = pipe.execute()
        value = results[0]

        if not value:
            return None

        if isinstance(value, bytes):
            value = value.decode("utf-8")

        try:
            return json.loads(value)
        except Exception:
            return None


class DeviceWebSocketTicketService:
    """
    Separate one-time ticket store for device WebSocket ingestion sessions.
    Never accepts or collides with user dashboard streaming tickets.
    """

    @staticmethod
    def create(
        *,
        device_id: str,
        gateway_id: str,
        key_id: str | None = None,
    ) -> str:
        redis = get_redis_client()
        ticket = secrets.token_urlsafe(32)
        payload = {
            "scope": "device_ingest",
            "device_id": str(device_id),
            "gateway_id": str(gateway_id),
            "key_id": key_id,
        }
        redis.set(
            f"{DEVICE_TICKET_PREFIX}{ticket}",
            json.dumps(payload),
            ex=TICKET_TTL_SECONDS,
        )
        return ticket

    @staticmethod
    def consume(ticket: str) -> dict | None:
        if not ticket:
            return None
        redis = get_redis_client()
        key = f"{DEVICE_TICKET_PREFIX}{ticket}"
        pipe = redis.pipeline()
        pipe.get(key)
        pipe.delete(key)
        results = pipe.execute()
        value = results[0]
        if not value:
            return None
        if isinstance(value, bytes):
            value = value.decode("utf-8")
        try:
            parsed = json.loads(value)
        except Exception:
            return None
        if not isinstance(parsed, dict) or parsed.get("scope") != "device_ingest":
            return None
        return parsed
