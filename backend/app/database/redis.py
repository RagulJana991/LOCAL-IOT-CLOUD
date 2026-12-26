"""
app/database/redis.py

Redis connection clients.
Separates short-timeout general cache/queue operations from the dedicated
blocking-read connection pool used by Redis Stream consumers (XREADGROUP BLOCK).
"""

import redis

from app.config.settings import settings

# General-purpose Redis connection pool (cache, pub/sub, non-blocking commands)
connection_pool = redis.ConnectionPool(
    host=settings.redis_host,
    port=settings.redis_port,
    password=settings.redis_password or None,
    db=settings.redis_db,
    max_connections=settings.redis_max_connections,
    decode_responses=True,
    socket_connect_timeout=settings.redis_socket_connect_timeout_seconds,
    socket_timeout=settings.redis_socket_timeout_seconds,
)

redis_client: redis.Redis = redis.Redis(connection_pool=connection_pool)

# Dedicated connection pool for blocking Redis Stream reads (XREADGROUP BLOCK)
# whose socket_timeout strictly exceeds TELEMETRY_BLOCK_MS + margin.
stream_connection_pool = redis.ConnectionPool(
    host=settings.redis_host,
    port=settings.redis_port,
    password=settings.redis_password or None,
    db=settings.redis_db,
    max_connections=max(4, min(settings.redis_max_connections, 10)),
    decode_responses=True,
    socket_connect_timeout=settings.redis_socket_connect_timeout_seconds,
    socket_timeout=settings.telemetry_stream_socket_timeout_seconds,
)

stream_redis_client: redis.Redis = redis.Redis(connection_pool=stream_connection_pool)


def get_redis_client() -> redis.Redis:
    """Return the global general-purpose Redis client instance."""
    return redis_client


def create_blocking_stream_redis_client(
    *,
    block_ms: int | None = None,
    socket_timeout: float | None = None,
) -> redis.Redis:
    """
    Create a dedicated Redis client configured for blocking stream reads with a
    socket_timeout guaranteed to exceed the blocking interval.
    """
    effective_block_ms = settings.telemetry_block_ms if block_ms is None else block_ms
    margin = max(1.0, float(settings.redis_stream_socket_timeout_margin_seconds))
    required_timeout = max(
        float(settings.redis_socket_timeout_seconds),
        max(0.0, float(effective_block_ms) / 1000.0) + margin,
    )
    effective_timeout = required_timeout if socket_timeout is None else max(float(socket_timeout), required_timeout)

    pool = redis.ConnectionPool(
        host=settings.redis_host,
        port=settings.redis_port,
        password=settings.redis_password or None,
        db=settings.redis_db,
        max_connections=4,
        decode_responses=True,
        socket_connect_timeout=settings.redis_socket_connect_timeout_seconds,
        socket_timeout=effective_timeout,
    )
    return redis.Redis(connection_pool=pool)


def get_stream_redis_client() -> redis.Redis:
    """Return the dedicated blocking-stream Redis client instance."""
    return stream_redis_client
