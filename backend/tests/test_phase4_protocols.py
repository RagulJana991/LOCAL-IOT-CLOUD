"""
Phase 4 acceptance and regression tests for PC1 LocalIoTCloud:
- Part A/F: Unified telemetry ingestion, timestamp preservation, idempotency
- Part B: HTTPS telemetry & heartbeat endpoints + auth failures + malformed payloads
- Part C: Authenticated CoAP server (HTTPS session bootstrap, HMAC-SHA256 & AES-256-GCM,
          replay protection, plaintext UDP credential rejection, coap-worker healthcheck)
- Part D: Device-scoped WebSocket ingestion endpoint (ticket & header auth, heartbeat, acks)
- Part E: Protocol adapter registry honesty, unsupported option rejection, runtime metrics
- Part G: End-to-end Redis Stream -> TelemetryWorker -> InfluxWriter -> Excel export
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import io
import json
import os
import socket
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import aiocoap
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
import openpyxl
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.mysql import CHAR as MYSQL_CHAR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

from app.config.settings import settings
from app.core.access_scope import AccessScope, get_access_scope
from app.core.auth import get_current_user
from app.database.base import Base
from app.database.session import get_db
import app.shared.services.hard_delete  # noqa: F401 - register all ORM models
from app.main import app
from app.modules.devices.models.device import Device
from app.modules.devices.schemas.device import DeviceCreate
from app.modules.devices.schemas.device_credential import DeviceCredentialCreate
from app.modules.devices.services.device_credential_service import DeviceCredentialService
from app.modules.devices.services.device_service import DeviceService
from app.modules.gateways.models.gateway import Gateway
from app.modules.organizations.models.organization import Organization
from app.modules.projects.models.project import Project
from app.modules.reports.generators.excel_generator import generate_telemetry_excel
from app.modules.sensors.models.sensor import Sensor
from app.modules.telemetry.coap.server import serve_coap_forever
from app.modules.telemetry.services.stream_consumer import TelemetryStreamConsumer
from app.modules.telemetry.services.telemetry_worker import TelemetryWorker
from app.modules.tenants.models.tenant import Tenant
from app.workers.healthcheck import main as healthcheck_main
from app.workers.heartbeat import WorkerHeartbeat


@compiles(MYSQL_CHAR, "sqlite")
def _compile_mysql_char_sqlite(element, compiler, **kw):
    return f"CHAR({element.length})"


class InMemoryRedis:
    """Thread-safe in-memory Redis double supporting strings, hashes, streams, and pubsub."""

    def __init__(self):
        self._lock = threading.Lock()
        self._kv: dict[str, tuple[str, float | None]] = {}
        self._hashes: dict[str, dict[str, str]] = {}
        self._lists: dict[str, list[str]] = {}
        self._streams: dict[str, list[tuple[str, dict[str, str]]]] = {}
        self._groups: dict[str, set[str]] = {}
        self._acked: set[tuple[str, str, str]] = set()
        self.published: list[tuple[str, str]] = []
        self._seq = 0

    def _purge_if_expired(self, key: str) -> None:
        item = self._kv.get(key)
        if item is not None:
            _, exp = item
            if exp is not None and time.time() >= exp:
                self._kv.pop(key, None)

    def ping(self) -> bool:
        return True

    def get(self, key: str):
        with self._lock:
            self._purge_if_expired(key)
            item = self._kv.get(key)
            return item[0] if item is not None else None

    def set(self, key: str, value: str, nx: bool = False, ex: int | None = None):
        with self._lock:
            self._purge_if_expired(key)
            if nx and key in self._kv:
                return None
            exp = (time.time() + ex) if ex else None
            self._kv[key] = (str(value), exp)
            return True

    def setex(self, key: str, seconds: int, value: str):
        return self.set(key, value, ex=seconds)

    def delete(self, *keys: str) -> int:
        with self._lock:
            count = 0
            for k in keys:
                if k in self._kv:
                    self._kv.pop(k, None)
                    count += 1
            return count

    def exists(self, key: str) -> int:
        with self._lock:
            self._purge_if_expired(key)
            return 1 if key in self._kv else 0

    def incr(self, key: str) -> int:
        with self._lock:
            self._purge_if_expired(key)
            cur = int(self._kv[key][0]) if key in self._kv else 0
            cur += 1
            exp = self._kv[key][1] if key in self._kv else None
            self._kv[key] = (str(cur), exp)
            return cur

    def expire(self, key: str, seconds: int) -> bool:
        return True

    def hset(self, key: str, field: str | None = None, value: str | None = None, mapping: dict | None = None):
        with self._lock:
            bucket = self._hashes.setdefault(key, {})
            if field is not None and value is not None:
                bucket[str(field)] = str(value)
            if mapping:
                for mk, mv in mapping.items():
                    bucket[str(mk)] = str(mv)
            return 1

    def hincrby(self, key: str, field: str, amount: int = 1) -> int:
        with self._lock:
            bucket = self._hashes.setdefault(key, {})
            cur = int(bucket.get(str(field), "0")) + amount
            bucket[str(field)] = str(cur)
            return cur

    def hgetall(self, key: str) -> dict[str, str]:
        with self._lock:
            return dict(self._hashes.get(key, {}))

    def hlen(self, key: str) -> int:
        with self._lock:
            return len(self._hashes.get(key, {}))

    def hdel(self, key: str, *fields: str) -> int:
        with self._lock:
            bucket = self._hashes.get(key, {})
            removed = 0
            for f in fields:
                if f in bucket:
                    bucket.pop(f, None)
                    removed += 1
            return removed

    def lpush(self, key: str, *values: str):
        with self._lock:
            lst = self._lists.setdefault(key, [])
            for v in values:
                lst.insert(0, str(v))
            return len(lst)

    def ltrim(self, key: str, start: int, end: int):
        with self._lock:
            lst = self._lists.get(key, [])
            self._lists[key] = lst[start : end + 1]

    def publish(self, channel: str, message: str):
        with self._lock:
            self.published.append((channel, str(message)))
            return 1

    def xgroup_create(self, name: str, groupname: str, id: str = "0", mkstream: bool = True):
        with self._lock:
            self._streams.setdefault(name, [])
            self._groups.setdefault(name, set()).add(groupname)

    def xadd(self, name: str, fields: dict[str, str], maxlen: int | None = None, approximate: bool = True) -> str:
        with self._lock:
            self._seq += 1
            msg_id = f"{int(time.time() * 1000)}-{self._seq}"
            stream = self._streams.setdefault(name, [])
            stream.append((msg_id, {str(k): str(v) for k, v in fields.items()}))
            return msg_id

    def xlen(self, name: str) -> int:
        with self._lock:
            return len(self._streams.get(name, []))

    def xreadgroup(self, groupname: str, consumername: str, streams: dict[str, str], count: int = 50, block: int = 5000):
        with self._lock:
            out = []
            for s_name in streams:
                entries = self._streams.get(s_name, [])
                undelivered = [
                    (mid, flds)
                    for mid, flds in entries
                    if (s_name, groupname, mid) not in self._acked
                ][:count]
                if undelivered:
                    out.append((s_name, undelivered))
            return out

    def xack(self, name: str, groupname: str, *ids: str) -> int:
        with self._lock:
            for mid in ids:
                self._acked.add((name, groupname, str(mid)))
            return len(ids)

    def xautoclaim(self, name: str, groupname: str, consumername: str, min_idle_time: int, start_id: str = "0-0", count: int = 50):
        return ("0-0", [], [])

    def pipeline(self):
        return _InMemoryPipeline(self)


class _InMemoryPipeline:
    def __init__(self, redis_obj: InMemoryRedis):
        self._r = redis_obj
        self._ops: list[tuple[str, tuple]] = []

    def get(self, key: str):
        self._ops.append(("get", (key,)))
        return self

    def delete(self, *keys: str):
        self._ops.append(("delete", keys))
        return self

    def execute(self):
        results = []
        for op, args in self._ops:
            if op == "get":
                results.append(self._r.get(*args))
            elif op == "delete":
                results.append(self._r.delete(*args))
        return results


def _make_session_factory():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autocommit=False, autoflush=False)


def _seed_protocol_devices(db):
    org = Organization(code="ORG_P4", name="Phase 4 Org", email="p4@test.local", status="ACTIVE")
    db.add(org)
    db.flush()
    tenant = Tenant(
        organization_id=org.id,
        code="TEN_P4",
        name="Phase 4 Tenant",
        email="ten4@test.local",
        status="ACTIVE",
    )
    db.add(tenant)
    db.flush()
    project = Project(tenant_id=tenant.id, code="PRJ_P4", name="Phase 4 Project", status="ACTIVE")
    db.add(project)
    db.flush()

    created = {}
    dev_svc = DeviceService()
    cred_svc = DeviceCredentialService()
    for proto in ("HTTP", "COAP", "WEBSOCKET"):
        gw = Gateway(
            project_id=project.id,
            code=f"GW_{proto}",
            name=f"Gateway {proto}",
            protocol=proto,
            status="ACTIVE",
            is_active=True,
        )
        db.add(gw)
        db.flush()

        dev_res = dev_svc.create_device(
            db,
            gw.id,
            DeviceCreate(
                code=f"DEV_{proto}",
                name=f"VES {proto} Device",
                device_category="VIRTUAL",
                management_method="VES_MANAGED",
                connectivity_protocol=proto,
                communication_mode="PUSH",
                status="ACTIVE",
            ),
        )
        sensor = Sensor(
            device_id=dev_res.id,
            code="NOZZLE_TEMP",
            name="Nozzle Temperature",
            sensor_type="TEMPERATURE",
            unit="C",
            data_type="number",
            status="ACTIVE",
            is_active=True,
        )
        db.add(sensor)
        db.flush()

        _, extra_key = cred_svc.create(db, dev_res.id, DeviceCredentialCreate(name=f"{proto} Test Key"))
        created[proto] = {
            "gateway_id": str(gw.id),
            "device_id": str(dev_res.id),
            "api_key": dev_res.api_key,
            "extra_key": extra_key,
            "sensor_code": "NOZZLE_TEMP",
        }

    db.commit()
    return created


def _patch_redis(fake_redis: InMemoryRedis):
    return (
        patch("app.database.redis.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.services.queue_manager.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.services.telemetry_ingest_service.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.services.coap_session_service.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.services.websocket_ticket_service.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.api.telemetry_router.get_redis_client", return_value=fake_redis),
        patch("app.modules.gateways.services.connection_verifier.get_redis_client", return_value=fake_redis),
        patch("app.modules.devices.services.protocol_config_service.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.services.telemetry_worker.get_redis_client", return_value=fake_redis),
        patch("app.modules.licensing.services.telemetry_limiter.check_telemetry_limits", return_value=True),
    )


def _find_free_udp_port() -> int:
    for _ in range(20):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            port = int(s.getsockname()[1])
            if 10000 <= port <= 60000:
                return port
    return 55683


def test_phase4a_http_ingestion_idempotency_auth_and_heartbeat():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    seeded = _seed_protocol_devices(db)
    http_info = seeded["HTTP"]
    coap_info = seeded["COAP"]

    fake_redis = InMemoryRedis()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1", role="SUPERADMIN", is_active=True)
    app.dependency_overrides[get_access_scope] = lambda: AccessScope(
        is_global=True, organization_id=None, tenant_id=None, role="SUPERADMIN"
    )

    patches = _patch_redis(fake_redis)
    client = TestClient(app)
    try:
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
            # 1. Valid HTTPS telemetry with original timestamp & event_id
            sample_ts = "2026-12-17T08:15:30Z"
            res = client.post(
                f"/api/v1/devices/{http_info['device_id']}/telemetry",
                headers={"X-Device-Key": http_info["api_key"]},
                json={
                    "sensor": "NOZZLE_TEMP",
                    "value": 218.6,
                    "timestamp": sample_ts,
                    "event_id": "http-evt-001",
                },
            )
            assert res.status_code == 202
            body = res.json()
            assert body["status"] == "Accepted"
            assert body["enqueued"] is True
            assert body["downstream_persisted"] is False
            assert body["duplicate"] is False
            assert body["event_id"] == "http-evt-001"
            assert body["stream_id"] is not None
            assert fake_redis.xlen(settings.telemetry_stream_name) == 1

            # 2. Idempotent retry with same event_id does not duplicate stream entry
            retry_res = client.post(
                f"/api/v1/devices/{http_info['device_id']}/telemetry",
                headers={"X-Device-Key": http_info["api_key"]},
                json={
                    "sensor": "NOZZLE_TEMP",
                    "value": 218.6,
                    "timestamp": sample_ts,
                    "event_id": "http-evt-001",
                },
            )
            assert retry_res.status_code == 202
            assert retry_res.json()["duplicate"] is True
            assert fake_redis.xlen(settings.telemetry_stream_name) == 1

            # 3. Invalid credentials (bad secret for known key_id + wrong device) rejected
            key_prefix = http_info["api_key"].split(".", 1)[0]
            bad_auth = client.post(
                f"/api/v1/devices/{http_info['device_id']}/telemetry",
                headers={"X-Device-Key": f"{key_prefix}.wrongsecret"},
                json={"sensor": "NOZZLE_TEMP", "value": 200.0},
            )
            assert bad_auth.status_code == 401

            wrong_dev = client.post(
                f"/api/v1/devices/{http_info['device_id']}/telemetry",
                headers={"X-Device-Key": coap_info["api_key"]},
                json={"sensor": "NOZZLE_TEMP", "value": 200.0},
            )
            assert wrong_dev.status_code == 403

            # 4. Malformed payload & unknown sensor rejected
            bad_payload = client.post(
                f"/api/v1/devices/{http_info['device_id']}/telemetry",
                headers={"X-Device-Key": http_info["api_key"]},
                json={"sensor": "NOZZLE_TEMP", "value": 200.0, "timestamp": "not-a-date"},
            )
            assert bad_payload.status_code == 422

            unknown_sensor = client.post(
                f"/api/v1/devices/{http_info['device_id']}/telemetry",
                headers={"X-Device-Key": http_info["api_key"]},
                json={"sensor": "UNKNOWN_SENSOR", "value": 10.0},
            )
            assert unknown_sensor.status_code == 404

            # 5. HTTP Heartbeat reports edge queue depth & retransmissions
            hb_res = client.post(
                f"/api/v1/devices/{http_info['device_id']}/heartbeat",
                headers={"X-Device-Key": http_info["api_key"]},
                json={
                    "protocol": "HTTP",
                    "adapter_state": "CONNECTED",
                    "offline_queue_depth": 4,
                    "retransmissions": 2,
                    "error_count": 1,
                },
            )
            assert hb_res.status_code == 200
            assert hb_res.json()["status"] == "ok"

            runtime = client.get(f"/api/v1/devices/{http_info['device_id']}/protocol-runtime")
            assert runtime.status_code == 200
            rt_json = runtime.json()
            assert rt_json["connection_state"] == "ONLINE"
            assert rt_json["message_count"] == 1
            assert rt_json["duplicate_count"] == 1
            assert rt_json["error_count"] >= 2
            assert rt_json["offline_queue_depth"] == 4
            assert rt_json["edge_retransmissions"] == 2
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_phase4b_coap_authenticated_ingestion_security_and_healthcheck(tmp_path):
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    seeded = _seed_protocol_devices(db)
    coap_info = seeded["COAP"]

    fake_redis = InMemoryRedis()
    app.dependency_overrides[get_db] = lambda: db
    patches = _patch_redis(fake_redis)
    client = TestClient(app)

    coap_port = _find_free_udp_port()
    stop_event = threading.Event()
    health_file = tmp_path / "coap-worker.health.json"
    hb = WorkerHeartbeat("coap-worker", redis_client=fake_redis, health_file=health_file)
    server_err: list[Exception] = []

    def _run_server():
        try:
            asyncio.run(
                serve_coap_forever(
                    stop_event=stop_event,
                    heartbeat=hb,
                    host="127.0.0.1",
                    port=coap_port,
                )
            )
        except Exception as exc:
            server_err.append(exc)

    try:
        with (
            patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9],
            patch("app.modules.telemetry.coap.resource.SessionLocal", SessionLocal),
        ):
            # Bootstrap ephemeral CoAP session over HTTPS
            sess_res = client.post(
                f"/api/v1/devices/{coap_info['device_id']}/coap-session",
                headers={"X-Device-Key": coap_info["api_key"]},
            )
            assert sess_res.status_code == 201
            sess = sess_res.json()
            session_id = sess["session_id"]
            session_key_b64 = sess["session_key"]
            key_bytes = base64.urlsafe_b64decode(session_key_b64 + "=" * (-len(session_key_b64) % 4))

            server_thread = threading.Thread(target=_run_server, daemon=True)
            server_thread.start()

            # Wait up to 3s for CoAP server to bind & record healthy heartbeat
            deadline = time.time() + 3.0
            while time.time() < deadline:
                healthy, _ = WorkerHeartbeat.check_health(
                    "coap-worker",
                    redis_client=fake_redis,
                    health_file=health_file,
                )
                if healthy:
                    break
                time.sleep(0.05)

            assert not server_err
            healthy, report = WorkerHeartbeat.check_health("coap-worker", redis_client=fake_redis, health_file=health_file)
            assert healthy is True
            assert report["loop_ready"] is True

            with patch("app.workers.healthcheck.WorkerHeartbeat.check_health", return_value=(True, report)):
                assert healthcheck_main(["coap-worker"]) == 0

            async def _exercise_coap():
                ctx = await aiocoap.Context.create_client_context()
                try:
                    # 1. Discovery / health endpoints
                    wkc_resp = await ctx.request(
                        aiocoap.Message(code=aiocoap.GET, uri=f"coap://127.0.0.1:{coap_port}/.well-known/core")
                    ).response
                    assert wkc_resp.code == aiocoap.Code.CONTENT

                    # 2. Reject plaintext reusable credential over unprotected UDP
                    leak_msg = aiocoap.Message(
                        code=aiocoap.POST,
                        uri=f"coap://127.0.0.1:{coap_port}/telemetry",
                        payload=json.dumps({"api_key": coap_info["api_key"], "sensor": "NOZZLE_TEMP", "value": 200}).encode("utf-8"),
                    )
                    leak_resp = await ctx.request(leak_msg).response
                    assert leak_resp.code == aiocoap.Code.FORBIDDEN

                    # 3. Signed HMAC-SHA256 telemetry (CON) -> application-level 2.04 Changed
                    ts_now = int(time.time())
                    nonce1 = "nonce-hmac-0001"
                    inner1 = json.dumps(
                        {
                            "sensor": "NOZZLE_TEMP",
                            "value": 221.3,
                            "timestamp": "2026-12-17T08:20:00Z",
                            "event_id": "coap-evt-001",
                        }
                    )
                    sig1 = hmac.new(key_bytes, f"{session_id}.{ts_now}.{nonce1}.{inner1}".encode("utf-8"), hashlib.sha256).hexdigest()
                    resp1 = await ctx.request(
                        aiocoap.Message(
                            code=aiocoap.POST,
                            uri=f"coap://127.0.0.1:{coap_port}/telemetry",
                            payload=json.dumps(
                                {
                                    "session_id": session_id,
                                    "ts": ts_now,
                                    "nonce": nonce1,
                                    "payload": inner1,
                                    "sig": sig1,
                                }
                            ).encode("utf-8"),
                        )
                    ).response
                    assert resp1.code == aiocoap.Code.CHANGED
                    body1 = json.loads(resp1.payload.decode("utf-8"))
                    assert body1["status"] == "Accepted"
                    assert body1["enqueued"] is True
                    assert body1["downstream_persisted"] is False
                    assert body1["transport_ack"] == "coap_changed_2_04"

                    # 4. Replay with same nonce must be rejected (4.01 Unauthorized)
                    replay_resp = await ctx.request(
                        aiocoap.Message(
                            code=aiocoap.POST,
                            uri=f"coap://127.0.0.1:{coap_port}/telemetry",
                            payload=json.dumps(
                                {
                                    "session_id": session_id,
                                    "ts": ts_now,
                                    "nonce": nonce1,
                                    "payload": inner1,
                                    "sig": sig1,
                                }
                            ).encode("utf-8"),
                        )
                    ).response
                    assert replay_resp.code == aiocoap.Code.UNAUTHORIZED

                    # 5. Encrypted AES-256-GCM AEAD telemetry -> 2.04 Changed
                    nonce2 = "nonce-aead-0002"
                    iv_bytes = os.urandom(12)
                    inner2 = json.dumps(
                        {
                            "sensor": "NOZZLE_TEMP",
                            "value": 222.7,
                            "timestamp": "2026-12-17T08:20:05Z",
                            "event_id": "coap-evt-002",
                        }
                    ).encode("utf-8")
                    aad = f"{session_id}.{ts_now}.{nonce2}".encode("utf-8")
                    ct_bytes = AESGCM(key_bytes).encrypt(iv_bytes, inner2, aad)
                    resp2 = await ctx.request(
                        aiocoap.Message(
                            code=aiocoap.POST,
                            uri=f"coap://127.0.0.1:{coap_port}/telemetry",
                            payload=json.dumps(
                                {
                                    "session_id": session_id,
                                    "ts": ts_now,
                                    "nonce": nonce2,
                                    "iv": base64.urlsafe_b64encode(iv_bytes).decode("ascii"),
                                    "ciphertext": base64.urlsafe_b64encode(ct_bytes).decode("ascii"),
                                }
                            ).encode("utf-8"),
                        )
                    ).response
                    assert resp2.code == aiocoap.Code.CHANGED
                    body2 = json.loads(resp2.payload.decode("utf-8"))
                    assert body2["event_id"] == "coap-evt-002"

                    # 6. CoAP Heartbeat -> 2.04 Changed
                    nonce3 = "nonce-hb-0003"
                    hb_inner = json.dumps({"offline_queue_depth": 0, "adapter_state": "CONNECTED"})
                    hb_sig = hmac.new(key_bytes, f"{session_id}.{ts_now}.{nonce3}.{hb_inner}".encode("utf-8"), hashlib.sha256).hexdigest()
                    hb_resp = await ctx.request(
                        aiocoap.Message(
                            code=aiocoap.POST,
                            uri=f"coap://127.0.0.1:{coap_port}/heartbeat",
                            payload=json.dumps(
                                {
                                    "session_id": session_id,
                                    "ts": ts_now,
                                    "nonce": nonce3,
                                    "payload": hb_inner,
                                    "sig": hb_sig,
                                }
                            ).encode("utf-8"),
                        )
                    ).response
                    assert hb_resp.code == aiocoap.Code.CHANGED
                finally:
                    await ctx.shutdown()

            asyncio.run(_exercise_coap())
            assert fake_redis.xlen(settings.telemetry_stream_name) == 2
    finally:
        stop_event.set()
        app.dependency_overrides.clear()
        db.close()


def test_phase4c_websocket_device_ingestion_separate_from_dashboard():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    seeded = _seed_protocol_devices(db)
    ws_info = seeded["WEBSOCKET"]
    http_info = seeded["HTTP"]

    fake_redis = InMemoryRedis()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1", role="SUPERADMIN", is_active=True)
    app.dependency_overrides[get_access_scope] = lambda: AccessScope(
        is_global=True, organization_id=None, tenant_id=None, role="SUPERADMIN"
    )

    patches = _patch_redis(fake_redis)
    client = TestClient(app)
    try:
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
            # 1. User dashboard WS ticket must NOT be accepted on device ingestion WS endpoint
            dash_ticket_res = client.post("/api/v1/telemetry/ws-ticket", json={"sensor_id": ws_info["device_id"]})
            assert dash_ticket_res.status_code == 200
            dash_ticket = dash_ticket_res.json()["ticket"]

            with pytest.raises(WebSocketDisconnect) as exc_dash:
                with client.websocket_connect(f"/api/v1/telemetry/ws/devices/{ws_info['device_id']}?ticket={dash_ticket}"):
                    pass
            assert exc_dash.value.code == 4401

            # 2. Raw api_key query param must be rejected
            with pytest.raises(WebSocketDisconnect) as exc_qs:
                with client.websocket_connect(f"/api/v1/telemetry/ws/devices/{ws_info['device_id']}?api_key={ws_info['api_key']}"):
                    pass
            assert exc_qs.value.code == 4401

            # 3. Wrong device credential header must be rejected (4403)
            with pytest.raises(WebSocketDisconnect) as exc_wrong:
                with client.websocket_connect(
                    f"/api/v1/telemetry/ws/devices/{ws_info['device_id']}",
                    headers={"X-Device-Key": http_info["api_key"]},
                ):
                    pass
            assert exc_wrong.value.code == 4403

            # 4. Valid one-time device ticket flow
            dev_ticket_res = client.post(
                f"/api/v1/devices/{ws_info['device_id']}/ws-ticket",
                headers={"X-Device-Key": ws_info["api_key"]},
            )
            assert dev_ticket_res.status_code == 201
            dev_ticket = dev_ticket_res.json()["ticket"]

            with client.websocket_connect(f"/api/v1/telemetry/ws/devices/{ws_info['device_id']}?ticket={dev_ticket}") as ws:
                welcome = json.loads(ws.receive_text())
                assert welcome["type"] == "connected"
                assert welcome["device_id"] == ws_info["device_id"]

                # Heartbeat with edge stats
                ws.send_text(
                    json.dumps(
                        {
                            "type": "heartbeat",
                            "seq": 1,
                            "stats": {"offline_queue_depth": 0, "retransmissions": 0, "adapter_state": "CONNECTED"},
                        }
                    )
                )
                hb_ack = json.loads(ws.receive_text())
                assert hb_ack["type"] == "heartbeat_ack"
                assert hb_ack["seq"] == 1

                # Telemetry frame + ack
                ws.send_text(
                    json.dumps(
                        {
                            "type": "telemetry",
                            "sensor": "NOZZLE_TEMP",
                            "value": 230.5,
                            "timestamp": "2026-12-17T08:25:00Z",
                            "event_id": "ws-evt-001",
                        }
                    )
                )
                t_ack = json.loads(ws.receive_text())
                assert t_ack["type"] == "telemetry_ack"
                assert t_ack["status"] == "Accepted"
                assert t_ack["enqueued"] is True
                assert t_ack["downstream_persisted"] is False
                assert t_ack["duplicate"] is False
                assert t_ack["event_id"] == "ws-evt-001"

                # Duplicate retry over WS
                ws.send_text(
                    json.dumps(
                        {
                            "type": "telemetry",
                            "sensor": "NOZZLE_TEMP",
                            "value": 230.5,
                            "timestamp": "2026-12-17T08:25:00Z",
                            "event_id": "ws-evt-001",
                        }
                    )
                )
                dup_ack = json.loads(ws.receive_text())
                assert dup_ack["duplicate"] is True

                # Malformed frame returns structured error without crashing session
                ws.send_text("{bad-json")
                err_frame = json.loads(ws.receive_text())
                assert err_frame["type"] == "error"
                assert err_frame["retryable"] is False

            assert fake_redis.xlen(settings.telemetry_stream_name) == 1
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_phase4_protocol_config_validation_and_end_to_end_worker_to_excel():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    seeded = _seed_protocol_devices(db)
    http_info = seeded["HTTP"]
    coap_info = seeded["COAP"]
    ws_info = seeded["WEBSOCKET"]

    fake_redis = InMemoryRedis()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1", role="SUPERADMIN", is_active=True)
    app.dependency_overrides[get_access_scope] = lambda: AccessScope(
        is_global=True, organization_id=None, tenant_id=None, role="SUPERADMIN"
    )
    patches = _patch_redis(fake_redis)
    client = TestClient(app)

    try:
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7], patches[8], patches[9]:
            # Adapter readiness honesty
            adapters = {a["protocol"]: a for a in client.get("/api/v1/devices/protocol-adapters").json()}
            assert adapters["MQTT"]["runtime_operational"] is True
            assert adapters["HTTP"]["runtime_operational"] is True
            assert adapters["COAP"]["runtime_operational"] is True
            assert adapters["WEBSOCKET"]["runtime_operational"] is True
            assert adapters["MODBUS_TCP"]["status"] == "CONFIG_ONLY"
            assert adapters["OPC_UA"]["runtime_operational"] is False

            # Unsupported CoAP no_sec & dtls_cert (when DTLSSocket missing) rejected cleanly
            bad_coap = client.put(
                f"/api/v1/devices/{coap_info['device_id']}/protocol-config",
                json={
                    "protocol": "COAP",
                    "communication_mode": "PUSH",
                    "config": {
                        "host": "150.50.170.2",
                        "udp_port": 5683,
                        "resource_uri": "/telemetry",
                        "security_mode": "no_sec",
                        "message_type": "CON",
                    },
                },
            )
            assert bad_coap.status_code == 422

            ok_coap = client.put(
                f"/api/v1/devices/{coap_info['device_id']}/protocol-config",
                json={
                    "protocol": "COAP",
                    "communication_mode": "PUSH",
                    "config": {
                        "host": "150.50.170.2",
                        "udp_port": 5683,
                        "resource_uri": "/telemetry",
                        "security_mode": "session_hmac",
                        "message_type": "CON",
                    },
                },
            )
            assert ok_coap.status_code == 200

            # Enqueue telemetry across HTTP and WebSocket with distinct timestamps (including older offline replay)
            t_newer = "2026-12-17T08:30:00Z"
            t_older = "2026-12-17T07:30:00Z"
            client.post(
                f"/api/v1/devices/{http_info['device_id']}/telemetry",
                headers={"X-Device-Key": http_info["api_key"]},
                json={"sensor": "NOZZLE_TEMP", "value": 210.0, "timestamp": t_newer, "event_id": "e2e-http-1"},
            )
            client.post(
                f"/api/v1/devices/{http_info['device_id']}/telemetry",
                headers={"X-Device-Key": http_info["api_key"]},
                json={"sensor": "NOZZLE_TEMP", "value": 195.0, "timestamp": t_older, "event_id": "e2e-http-2"},
            )

            with client.websocket_connect(
                f"/api/v1/telemetry/ws/devices/{ws_info['device_id']}",
                headers={"X-Device-Key": ws_info["api_key"]},
            ) as ws:
                ws.receive_text()
                ws.send_text(
                    json.dumps(
                        {
                            "type": "telemetry",
                            "sensor": "NOZZLE_TEMP",
                            "value": 212.5,
                            "timestamp": t_newer,
                            "event_id": "e2e-ws-1",
                        }
                    )
                )
                ws.receive_text()

            # Process stream via TelemetryWorker -> verify InfluxWriter & Excel export
            consumer = TelemetryStreamConsumer(
                "phase4-e2e",
                redis_client=fake_redis,
                blocking_redis_client=fake_redis,
            )
            worker = TelemetryWorker(consumer=consumer)
            worker.SessionLocal = SessionLocal

            written_records: list[dict] = []

            def _capture_influx(records):
                written_records.extend(records)

            with (
                patch("app.modules.telemetry.services.telemetry_worker.InfluxWriter.write_batch", side_effect=_capture_influx),
                patch("app.modules.rules.engine.runner.RuleEngineRunner.evaluate_and_trigger"),
            ):
                messages = consumer.read()
                assert len(messages) == 3
                for mid, env in messages:
                    assert worker._process_single_message(mid, env) is True

                # Re-running the same event_id in worker must skip duplicate Influx write
                dup_mid, dup_env = messages[0]
                assert worker._process_single_message("dup-msg-1", dup_env) is True

            assert len(written_records) == 3
            http_recs = [r for r in written_records if r["device_id"] == http_info["device_id"]]
            assert [r["timestamp"].isoformat() for r in http_recs] == [
                "2026-12-17T08:30:00+00:00",
                "2026-12-17T07:30:00+00:00",
            ]

            # Monotonic last_seen: older buffered sample did NOT regress newer last_seen
            refreshed_http = db.get(Device, http_info["device_id"])
            assert refreshed_http.last_seen.replace(tzinfo=None) == datetime(2026, 12, 17, 8, 30, 0)

            # Verify Excel export builds valid multi-sheet workbook from the processed telemetry
            xlsx_bytes = generate_telemetry_excel(
                {
                    "summary": {"Title": "Phase 4 Multi-Protocol Telemetry"},
                    "readings": [
                        {
                            "timestamp": r["timestamp"].isoformat(),
                            "device_id": r["device_id"],
                            "sensor_code": r["sensor_code"],
                            "sensor_name": r["sensor_name"],
                            "value": r["value"],
                            "unit": r["unit"] or "C",
                        }
                        for r in written_records
                    ],
                    "sensor_stats": [],
                    "assets_summary": [],
                }
            )
            wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
            assert "Telemetry Readings" in wb.sheetnames
            assert wb["Telemetry Readings"].max_row == 4  # header + 3 readings
    finally:
        app.dependency_overrides.clear()
        db.close()
