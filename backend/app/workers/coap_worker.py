"""
app/workers/coap_worker.py

Standalone entrypoint for CoAP Telemetry Ingestion Worker.
Binds the aiocoap UDP server (default port 5683), verifies authenticated
session requests, enqueues validated telemetry into Redis Streams, and
reports WorkerHeartbeat('coap-worker') health state for Docker HEALTHCHECK.
"""

from __future__ import annotations

import asyncio
import logging
import threading

import app.database.models  # noqa: F401 - register all SQLAlchemy mappers
from app.modules.telemetry.coap.server import serve_coap_forever
from app.workers.heartbeat import WorkerHeartbeat
from app.workers.runtime import WorkerRuntime

logger = logging.getLogger(__name__)


def run_coap_worker(stop_event: threading.Event) -> None:
    heartbeat = WorkerHeartbeat("coap-worker")
    try:
        asyncio.run(serve_coap_forever(stop_event=stop_event, heartbeat=heartbeat))
    except Exception as exc:
        heartbeat.mark_unhealthy(str(exc))
        raise
    finally:
        heartbeat.clear()


def main() -> None:
    runtime = WorkerRuntime()
    runtime.run(
        worker_name="coap-worker",
        target=run_coap_worker,
    )


if __name__ == "__main__":
    main()
