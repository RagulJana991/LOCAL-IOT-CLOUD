"""
app/modules/telemetry/services/stream_consumer.py

Redis Stream Consumer Group manager for Telemetry Processing Workers.
Handles consumer identification, stream reading (XREADGROUP), explicit message ACK (XACK),
stale message reclamation (XAUTOCLAIM), and Dead Letter Queue (DLQ) routing.
"""

import json
import logging
import os
import socket
import uuid
from typing import Any, Dict, List, Tuple

from redis.exceptions import ResponseError

from app.config.settings import settings
from app.database.redis import (
    create_blocking_stream_redis_client,
    get_redis_client,
    get_stream_redis_client,
)

logger = logging.getLogger(__name__)


def create_consumer_name() -> str:
    """Generates a unique consumer process identifier."""
    hostname = socket.gethostname()
    pid = os.getpid()
    suffix = uuid.uuid4().hex[:8]
    return f"{hostname}-{pid}-{suffix}"


def ensure_telemetry_consumer_group(redis_client=None) -> None:
    """Creates the telemetry Redis consumer group if it doesn't already exist."""
    r = redis_client or get_redis_client()
    try:
        r.xgroup_create(
            name=settings.telemetry_stream_name,
            groupname=settings.telemetry_consumer_group,
            id="0",
            mkstream=True,
        )
        logger.info(f"Created telemetry consumer group: '{settings.telemetry_consumer_group}'")
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


class TelemetryStreamConsumer:
    """
    Consumer Group client for durable telemetry stream reading.
    Uses a dedicated blocking Redis connection whose socket_timeout strictly
    exceeds TELEMETRY_BLOCK_MS so idle stream reads return cleanly.
    """

    def __init__(
        self,
        consumer_name: str | None = None,
        *,
        redis_client=None,
        blocking_redis_client=None,
        block_ms: int | None = None,
    ):
        self.redis = redis_client or get_redis_client()
        self.block_ms = settings.telemetry_block_ms if block_ms is None else block_ms
        if blocking_redis_client is not None:
            self.blocking_redis = blocking_redis_client
        elif block_ms is not None and block_ms != settings.telemetry_block_ms:
            self.blocking_redis = create_blocking_stream_redis_client(block_ms=self.block_ms)
        else:
            self.blocking_redis = get_stream_redis_client()

        self.stream = settings.telemetry_stream_name
        self.group = settings.telemetry_consumer_group
        self.consumer = consumer_name or create_consumer_name()

        self._validate_blocking_timeout()
        ensure_telemetry_consumer_group(self.redis)
        logger.info(
            f"TelemetryStreamConsumer initialized ({self.consumer}, block_ms={self.block_ms})"
        )

    def _validate_blocking_timeout(self) -> None:
        """Warn if a custom blocking client has a socket_timeout <= block_ms."""
        pool = getattr(self.blocking_redis, "connection_pool", None)
        kwargs = getattr(pool, "connection_kwargs", {}) if pool is not None else {}
        sock_timeout = kwargs.get("socket_timeout")
        if sock_timeout is not None and float(sock_timeout) <= (float(self.block_ms) / 1000.0):
            logger.warning(
                f"Blocking Redis socket_timeout ({sock_timeout}s) does not exceed "
                f"telemetry_block_ms ({self.block_ms}ms)."
            )

    def _parse_stream_entries(self, raw_messages: Any) -> List[Tuple[str, Dict[str, Any]]]:
        messages: List[Tuple[str, Dict[str, Any]]] = []
        if not isinstance(raw_messages, (list, tuple)):
            return messages

        for item in raw_messages:
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                continue
            message_id, fields = item
            if isinstance(message_id, bytes):
                message_id = message_id.decode("utf-8")

            if not isinstance(fields, dict):
                continue

            data = fields.get(b"data") if b"data" in fields else fields.get("data")
            if isinstance(data, bytes):
                data = data.decode("utf-8")

            if not data or not isinstance(data, str):
                logger.warning(f"Telemetry stream message {message_id} missing payload data.")
                continue

            try:
                envelope = json.loads(data)
                messages.append((str(message_id), envelope))
            except Exception as err:
                logger.error(f"Failed parsing json envelope for message {message_id}: {err}")

        return messages

    def read(self) -> List[Tuple[str, Dict[str, Any]]]:
        """
        Reads new unacknowledged stream messages for this consumer group.
        Idle reads with no new messages return [] cleanly.
        """
        results = self.blocking_redis.xreadgroup(
            groupname=self.group,
            consumername=self.consumer,
            streams={self.stream: ">"},
            count=settings.telemetry_read_count,
            block=self.block_ms,
        )

        if not results:
            return []

        messages: List[Tuple[str, Dict[str, Any]]] = []
        for _, stream_messages in results:
            messages.extend(self._parse_stream_entries(stream_messages))

        return messages

    def acknowledge(self, message_id: str) -> None:
        """Issues XACK for a successfully processed message."""
        self.redis.xack(self.stream, self.group, message_id)

    def claim_stale(self, count: int = 50) -> List[Tuple[str, Dict[str, Any]]]:
        """
        Reclaims idle pending messages (> TELEMETRY_PENDING_IDLE_MS) using XAUTOCLAIM.
        """
        try:
            result = self.redis.xautoclaim(
                name=self.stream,
                groupname=self.group,
                consumername=self.consumer,
                min_idle_time=settings.telemetry_pending_idle_ms,
                start_id="0-0",
                count=count,
            )

            if not result or not isinstance(result, (list, tuple)) or len(result) < 2:
                return []

            raw_messages = result[1]
            return self._parse_stream_entries(raw_messages)
        except Exception as exc:
            logger.warning(f"XAUTOCLAIM failed or not supported by Redis version: {exc}")
            return []

    def increment_failure(self, message_id: str) -> int:
        """Increments and returns the failure counter for a specific message_id."""
        key = f"localiot:telemetry:failures:{message_id}"
        count = self.redis.incr(key)
        self.redis.expire(key, 86400)
        return int(count)

    def clear_failure(self, message_id: str) -> None:
        """Deletes the failure counter for a message_id."""
        self.redis.delete(f"localiot:telemetry:failures:{message_id}")

    def move_to_dlq(self, message_id: str, envelope: Dict[str, Any], error_msg: str) -> None:
        """
        Appends a poison message to the Dead Letter Queue (DLQ) stream and ACKs original.
        """
        dlq_fields = {
            "original_message_id": str(message_id),
            "data": json.dumps(envelope, default=str),
            "error": str(error_msg)[:2000],
        }
        self.redis.xadd(name=settings.telemetry_dlq_stream, fields=dlq_fields)
        self.acknowledge(message_id)
        self.clear_failure(message_id)
        logger.error(f"Moved telemetry message {message_id} to DLQ stream: {settings.telemetry_dlq_stream}")
