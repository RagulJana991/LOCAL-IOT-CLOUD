"""
app/workers/heartbeat.py

Worker process heartbeat and liveness/readiness monitoring for LocalIoTCloud.

Tracks both:
  1. Local process health metadata (PID, loop progress timestamp, state, Redis status)
     for container-level Docker HEALTHCHECK evaluation.
  2. Redis heartbeat/status keys so platform administration endpoints can inspect
     live worker health and progress across containers.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import socket
import tempfile
import time
from typing import Any

import psutil

from app.database.redis import get_redis_client

logger = logging.getLogger(__name__)

HEARTBEAT_TTL_SECONDS = 30
DEFAULT_MAX_STALL_SECONDS = 30.0


def default_health_file(service_name: str) -> Path:
    return Path(tempfile.gettempdir()) / f"localiot-worker-{service_name}.health.json"


class WorkerHeartbeat:
    def __init__(
        self,
        service_name: str,
        *,
        redis_client=None,
        health_file: str | Path | None = None,
    ):
        self.service_name = service_name
        self.hostname = socket.gethostname()
        self.pid = os.getpid()
        self._redis_client = redis_client
        self.health_file = Path(health_file) if health_file else default_health_file(service_name)
        self.loop_iterations = 0
        self.last_progress_ts: float | None = None
        self.last_processed_ts: float | None = None
        self.last_error: str | None = None
        self.state = "starting"
        self.redis_connected = False
        self._write_local_state()

    @property
    def key(self) -> str:
        return f"localiot:worker:{self.service_name}:heartbeat"

    @property
    def status_key(self) -> str:
        return f"localiot:worker:{self.service_name}:status"

    def _get_redis(self):
        return self._redis_client or get_redis_client()

    def _build_state_dict(self, now: float | None = None) -> dict[str, Any]:
        ts = time.time() if now is None else now
        return {
            "service": self.service_name,
            "pid": self.pid,
            "hostname": self.hostname,
            "state": self.state,
            "redis_connected": self.redis_connected,
            "loop_iterations": self.loop_iterations,
            "last_progress_ts": self.last_progress_ts,
            "last_processed_ts": self.last_processed_ts,
            "last_error": self.last_error,
            "updated_at": ts,
        }

    def _write_local_state(self, now: float | None = None) -> None:
        try:
            self.health_file.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.health_file.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(self._build_state_dict(now=now)), encoding="utf-8")
            os.replace(tmp_path, self.health_file)
        except Exception as exc:
            logger.warning(f"WorkerHeartbeat[{self.service_name}] failed writing local health state: {exc}")

    def beat(self, *, processed: bool = False) -> None:
        now = time.time()
        self.loop_iterations += 1
        self.last_progress_ts = now
        if processed:
            self.last_processed_ts = now
        self.state = "ready"
        self.last_error = None

        try:
            redis_client = self._get_redis()
            payload = f"{self.hostname}:{int(now)}"
            redis_client.setex(self.key, HEARTBEAT_TTL_SECONDS, payload)
            self.redis_connected = True
            redis_client.setex(
                self.status_key,
                HEARTBEAT_TTL_SECONDS,
                json.dumps(self._build_state_dict(now=now)),
            )
        except Exception as exc:
            self.redis_connected = False
            self.state = "unhealthy"
            self.last_error = f"Redis heartbeat failed: {exc}"
            logger.warning(f"WorkerHeartbeat[{self.service_name}] failed to record beat: {exc}")

        self._write_local_state(now=now)

    def mark_unhealthy(self, error: str) -> None:
        now = time.time()
        self.state = "unhealthy"
        self.last_error = str(error)[:1000]
        try:
            redis_client = self._get_redis()
            redis_client.delete(self.key)
            self.redis_connected = True
            redis_client.setex(
                self.status_key,
                HEARTBEAT_TTL_SECONDS,
                json.dumps(self._build_state_dict(now=now)),
            )
        except Exception:
            self.redis_connected = False

        self._write_local_state(now=now)

    def clear(self) -> None:
        self.state = "stopping"
        try:
            redis_client = self._get_redis()
            redis_client.delete(self.key)
            redis_client.delete(self.status_key)
        except Exception as exc:
            logger.warning(f"WorkerHeartbeat[{self.service_name}] failed to clear beat: {exc}")

        try:
            if self.health_file.exists():
                self.health_file.unlink()
        except Exception:
            pass

    @staticmethod
    def check_health(
        service_name: str,
        *,
        max_stall_seconds: float = DEFAULT_MAX_STALL_SECONDS,
        require_redis: bool = True,
        redis_client=None,
        health_file: str | Path | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        """
        Evaluate worker process liveness, processing-loop readiness/progress,
        and Redis connectivity independently.
        """
        target_file = Path(health_file) if health_file else default_health_file(service_name)
        report: dict[str, Any] = {
            "service": service_name,
            "healthy": False,
            "process_alive": False,
            "loop_ready": False,
            "redis_connected": False,
            "state": "missing",
            "seconds_since_progress": None,
            "last_error": None,
        }

        if not target_file.exists():
            report["last_error"] = f"Health state file missing: {target_file}"
            return False, report

        try:
            data = json.loads(target_file.read_text(encoding="utf-8"))
        except Exception as exc:
            report["state"] = "corrupt"
            report["last_error"] = f"Failed reading health file: {exc}"
            return False, report

        pid = data.get("pid")
        state = str(data.get("state") or "unknown")
        last_progress_ts = data.get("last_progress_ts")
        last_error = data.get("last_error")

        process_alive = bool(isinstance(pid, int) and pid > 0 and psutil.pid_exists(pid))
        now = time.time()
        seconds_since_progress = (
            round(max(0.0, now - float(last_progress_ts)), 2)
            if last_progress_ts is not None
            else None
        )
        loop_ready = bool(
            state == "ready"
            and seconds_since_progress is not None
            and seconds_since_progress <= float(max_stall_seconds)
        )

        redis_connected = False
        redis_err = None
        if require_redis:
            try:
                client = redis_client or get_redis_client()
                redis_connected = bool(client.ping()) and bool(data.get("redis_connected", False))
            except Exception as exc:
                redis_connected = False
                redis_err = str(exc)
        else:
            redis_connected = bool(data.get("redis_connected", True))

        healthy = process_alive and loop_ready and (redis_connected if require_redis else True)
        report.update(
            {
                "healthy": healthy,
                "pid": pid,
                "process_alive": process_alive,
                "loop_ready": loop_ready,
                "redis_connected": redis_connected,
                "state": state,
                "loop_iterations": data.get("loop_iterations", 0),
                "seconds_since_progress": seconds_since_progress,
                "last_error": redis_err or last_error,
            }
        )
        return healthy, report
