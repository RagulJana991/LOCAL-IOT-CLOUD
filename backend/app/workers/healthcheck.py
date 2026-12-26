"""
app/workers/healthcheck.py

CLI Docker HEALTHCHECK entrypoint for background workers.
Usage:
    python -m app.workers.healthcheck telemetry-worker
"""

from __future__ import annotations

import json
import sys

from app.workers.heartbeat import DEFAULT_MAX_STALL_SECONDS, WorkerHeartbeat


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print(json.dumps({"healthy": False, "error": "Missing worker service name argument"}))
        return 1

    service_name = args[0]
    max_stall = float(args[1]) if len(args) > 1 else DEFAULT_MAX_STALL_SECONDS
    healthy, report = WorkerHeartbeat.check_health(service_name, max_stall_seconds=max_stall)
    print(json.dumps(report))
    return 0 if healthy else 1


if __name__ == "__main__":
    raise SystemExit(main())
