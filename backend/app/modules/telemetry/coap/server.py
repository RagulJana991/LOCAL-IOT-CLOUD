"""
app/modules/telemetry/coap/server.py

Standalone entrypoint for the CoAP ingestion server.
Delegates to the unified CoAP worker runner so process lifecycle and
WorkerHeartbeat ('coap-worker') health checks remain consistent.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading

import aiocoap.resource as resource
from aiocoap import Context

import app.database.models  # noqa: F401 - register all SQLAlchemy mappers
from app.modules.telemetry.coap.resource import (
    HealthResource,
    HeartbeatResource,
    TelemetryResource,
)
from app.workers.heartbeat import WorkerHeartbeat

logger = logging.getLogger(__name__)


def build_coap_site() -> resource.Site:
    root = resource.Site()
    root.add_resource(
        [".well-known", "core"],
        resource.WKCResource(root.get_resources_as_linkheader),
    )
    root.add_resource(["telemetry"], TelemetryResource())
    root.add_resource(["heartbeat"], HeartbeatResource())
    root.add_resource(["health"], HealthResource())
    return root


async def serve_coap_forever(
    stop_event: threading.Event | None = None,
    heartbeat: WorkerHeartbeat | None = None,
    host: str = "0.0.0.0",
    port: int | None = None,
) -> None:
    bind_port = port if port is not None else int(os.getenv("COAP_PORT", "5683"))
    root = build_coap_site()
    protocol = None

    try:
        protocol = await Context.create_server_context(root, bind=(host, bind_port))
        logger.info("CoAP Server started on coap://%s:%s (/telemetry, /heartbeat, /health)", host, bind_port)
        if heartbeat:
            heartbeat.beat()

        while stop_event is None or not stop_event.is_set():
            if heartbeat:
                heartbeat.beat()
            await asyncio.sleep(5.0)
    except Exception as exc:
        logger.exception("CoAP server failed: %s", exc)
        if heartbeat:
            heartbeat.mark_unhealthy(str(exc))
        raise
    finally:
        if protocol is not None:
            await protocol.shutdown()
        if heartbeat:
            heartbeat.clear()


async def main() -> None:
    heartbeat = WorkerHeartbeat("coap-worker")
    await serve_coap_forever(heartbeat=heartbeat)


if __name__ == "__main__":
    asyncio.run(main())
