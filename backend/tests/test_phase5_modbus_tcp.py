"""
Phase 5 regression and end-to-end verification tests for gateway-managed
Modbus TCP industrial devices.
"""

from __future__ import annotations

import io
import json
import socket
import struct
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
import openpyxl
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.mysql import CHAR as MYSQL_CHAR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config.settings import settings
from app.core.access_scope import AccessScope, get_access_scope
from app.core.auth import get_current_user
from app.database.base import Base
from app.database.session import get_db
import app.shared.services.hard_delete  # noqa: F401 - register all ORM models
from app.main import app
from app.modules.devices.models.device import Device
from app.modules.devices.schemas.device import DeviceCreate
from app.modules.devices.services.device_service import DeviceService
from app.modules.gateways.models.gateway import Gateway
from app.modules.organizations.models.organization import Organization
from app.modules.projects.models.project import Project
from app.modules.reports.generators.excel_generator import generate_telemetry_excel
from app.modules.sensors.models.sensor import Sensor
from app.modules.sensors.schemas.sensor import ModbusRegisterMapping, SensorCreate
from app.modules.sensors.services.sensor_service import SensorService
from app.modules.telemetry.services.mqtt_listener import MQTTListener
from app.modules.telemetry.services.stream_consumer import TelemetryStreamConsumer
from app.modules.telemetry.services.telemetry_worker import TelemetryWorker
from app.modules.tenants.models.tenant import Tenant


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

    def ping(self) -> bool:
        return True

    def get(self, key: str):
        with self._lock:
            item = self._kv.get(key)
            return item[0] if item is not None else None

    def set(self, key: str, value: str, nx: bool = False, ex: int | None = None):
        with self._lock:
            if nx and key in self._kv:
                return None
            self._kv[key] = (str(value), (time.time() + ex) if ex else None)
            return True

    def setex(self, key: str, seconds: int, value: str):
        return self.set(key, value, ex=seconds)

    def delete(self, *keys: str) -> int:
        with self._lock:
            return sum(1 for k in keys if self._kv.pop(k, None) is not None)

    def exists(self, key: str) -> int:
        with self._lock:
            return 1 if key in self._kv else 0

    def incr(self, key: str) -> int:
        with self._lock:
            cur = int(self._kv[key][0]) + 1 if key in self._kv else 1
            self._kv[key] = (str(cur), None)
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
            return sum(1 for f in fields if bucket.pop(f, None) is not None)

    def lpush(self, key: str, *values: str):
        with self._lock:
            lst = self._lists.setdefault(key, [])
            for v in values:
                lst.insert(0, str(v))
            return len(lst)

    def ltrim(self, key: str, start: int, end: int):
        with self._lock:
            self._lists[key] = self._lists.get(key, [])[start : end + 1]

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
            self._streams.setdefault(name, []).append((msg_id, {str(k): str(v) for k, v in fields.items()}))
            return msg_id

    def xlen(self, name: str) -> int:
        with self._lock:
            return len(self._streams.get(name, []))

    def xreadgroup(self, groupname: str, consumername: str, streams: dict[str, str], count: int = 50, block: int = 5000):
        with self._lock:
            out = []
            for s_name in streams:
                undelivered = [
                    (mid, flds)
                    for mid, flds in self._streams.get(s_name, [])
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


@compiles(MYSQL_CHAR, "sqlite")
def _compile_mysql_char_sqlite(element, compiler, **kw):
    return f"CHAR({element.length})"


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


def _patch_all_redis(fake_redis: InMemoryRedis):
    return (
        patch("app.database.redis.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.services.queue_manager.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.services.telemetry_ingest_service.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.services.telemetry_worker.get_redis_client", return_value=fake_redis),
        patch("app.modules.gateways.services.connection_verifier.get_redis_client", return_value=fake_redis),
        patch("app.modules.devices.services.protocol_config_service.get_redis_client", return_value=fake_redis),
        patch("app.modules.licensing.services.telemetry_limiter.check_telemetry_limits", return_value=True),
    )


def _seed_industrial_setup(db):
    org_a = Organization(code="ORG_IND_A", name="Industrial Org A", email="orga@ind.local", status="ACTIVE")
    org_b = Organization(code="ORG_IND_B", name="Industrial Org B", email="orgb@ind.local", status="ACTIVE")
    db.add_all([org_a, org_b])
    db.flush()

    ten_a = Tenant(organization_id=org_a.id, code="TEN_IND_A", name="Tenant A", email="tena@ind.local", status="ACTIVE")
    ten_b = Tenant(organization_id=org_b.id, code="TEN_IND_B", name="Tenant B", email="tenb@ind.local", status="ACTIVE")
    db.add_all([ten_a, ten_b])
    db.flush()

    prj_a = Project(tenant_id=ten_a.id, code="PRJ_IND_A", name="Project A", status="ACTIVE")
    prj_b = Project(tenant_id=ten_b.id, code="PRJ_IND_B", name="Project B", status="ACTIVE")
    db.add_all([prj_a, prj_b])
    db.flush()

    gw = Gateway(
        project_id=prj_a.id,
        code="VES-MBTCP-01",
        name="VES Modbus TCP Gateway 01",
        protocol="MQTT",
        ip_address="150.50.170.1",
        status="ACTIVE",
        is_active=True,
    )
    gw_b = Gateway(
        project_id=prj_b.id,
        code="OTHER-GW-B",
        name="Other Org Gateway",
        protocol="MQTT",
        status="ACTIVE",
        is_active=True,
    )
    db.add_all([gw, gw_b])
    db.flush()

    dev_svc = DeviceService()
    dev = dev_svc.create_device(
        db,
        gw.id,
        DeviceCreate(
            code="VES-MB-3DP-01",
            name="Virtual Modbus 3D Printer",
            device_type="sensor_node",
            device_category="INDUSTRIAL",
            management_method="GATEWAY_MANAGED",
            connectivity_protocol="MODBUS_TCP",
            gateway_transport_protocol="MQTT",
            communication_mode="POLLING",
            ip_address="150.50.170.1",
            status="ACTIVE",
        ),
    )

    sensor_svc = SensorService()
    s1 = sensor_svc.create_sensor(
        db,
        dev.id,
        SensorCreate(
            code="NOZZLE_TEMP",
            name="Nozzle Temperature",
            sensor_type="TEMPERATURE",
            unit="°C",
            data_type="number",
            sampling_interval=5,
            register_mapping=ModbusRegisterMapping(
                unit_id=1,
                function_code=3,
                register_address=0,
                register_offset=0,
                register_count=1,
                data_type="uint16",
                scale=0.1,
                offset=0.0,
                polling_interval_sec=5,
            ),
        ),
    )
    s2 = sensor_svc.create_sensor(
        db,
        dev.id,
        SensorCreate(
            code="POWER",
            name="Power Draw",
            sensor_type="POWER",
            unit="W",
            data_type="number",
            sampling_interval=5,
            register_mapping=ModbusRegisterMapping(
                unit_id=1,
                function_code=3,
                register_address=2,
                register_offset=0,
                register_count=2,
                data_type="float32",
                word_order="big",
                byte_order="big",
                scale=1.0,
                offset=0.0,
                polling_interval_sec=5,
            ),
        ),
    )
    db.commit()
    return {
        "org_a": org_a,
        "org_b": org_b,
        "gateway": gw,
        "device": dev,
        "sensors": [s1, s2],
    }


def test_modbus_tcp_register_mapping_profile_and_tenant_boundaries():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    seeded = _seed_industrial_setup(db)
    dev = seeded["device"]
    org_a = seeded["org_a"]
    org_b = seeded["org_b"]

    fake_redis = InMemoryRedis()
    patches = _patch_all_redis(fake_redis)

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u-a", role="ORG_ADMIN", is_active=True)
    app.dependency_overrides[get_access_scope] = lambda: AccessScope(
        is_global=False, organization_id=org_a.id, tenant_id=None, role="ORG_ADMIN"
    )
    client = TestClient(app)

    try:
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
            # 1. Save Modbus TCP protocol config (separated from MQTT gateway uplink)
            put_res = client.put(
                f"/api/v1/devices/{dev.id}/protocol-config",
                json={
                    "protocol": "MODBUS_TCP",
                    "communication_mode": "POLLING",
                    "credential_ref": None,
                    "config": {
                        "host": "150.50.170.1",
                        "port": 502,
                        "unit_id": 1,
                        "function_code": 3,
                        "polling_interval_sec": 5,
                        "timeout_ms": 2000,
                        "retries": 2,
                        "uplink_protocol": "MQTT",
                        "register_map": [
                            {
                                "name": "NOZZLE_TEMP",
                                "sensor_code": "NOZZLE_TEMP",
                                "unit_id": 1,
                                "function_code": 3,
                                "address": 0,
                                "register_offset": 0,
                                "count": 1,
                                "data_type": "uint16",
                                "scale": 0.1,
                                "offset": 0.0,
                                "polling_interval_sec": 5,
                            },
                            {
                                "name": "POWER",
                                "sensor_code": "POWER",
                                "unit_id": 1,
                                "function_code": 3,
                                "address": 2,
                                "register_offset": 0,
                                "count": 2,
                                "data_type": "float32",
                                "word_order": "big",
                                "scale": 1.0,
                                "offset": 0.0,
                                "polling_interval_sec": 5,
                            },
                        ],
                    },
                },
            )
            assert put_res.status_code == 200
            cfg_body = put_res.json()
            assert cfg_body["protocol"] == "MODBUS_TCP"
            assert cfg_body["gateway_transport_protocol"] == "MQTT"

            # 2. Industrial profile endpoint (both user-scoped and device-key-scoped)
            prof_res = client.get(f"/api/v1/devices/{dev.id}/industrial-profile")
            assert prof_res.status_code == 200
            prof = prof_res.json()
            assert prof["equipment_protocol"] == "MODBUS_TCP"
            assert prof["gateway_uplink_protocol"] == "MQTT"
            assert prof["modbus_tcp"]["port"] == 502
            assert len(prof["sensor_mappings"]) == 2
            by_code = {m["sensor_code"]: m for m in prof["sensor_mappings"]}
            assert by_code["NOZZLE_TEMP"]["scale"] == 0.1
            assert by_code["POWER"]["data_type"] == "float32"
            assert by_code["POWER"]["register_count"] == 2

            edge_prof = client.get(
                f"/api/v1/devices/{dev.id}/modbus-profile",
                headers={"X-Device-Key": dev.api_key},
            )
            assert edge_prof.status_code == 200
            assert edge_prof.json()["device_id"] == dev.id

            # 3. Organization / tenant isolation: ORG_B must NOT see or access ORG_A's device
            app.dependency_overrides[get_access_scope] = lambda: AccessScope(
                is_global=False, organization_id=org_b.id, tenant_id=None, role="ORG_ADMIN"
            )
            assert client.get("/api/v1/devices/").json() == []
            assert client.get(f"/api/v1/devices/{dev.id}/industrial-profile").status_code == 404
            assert client.get(f"/api/v1/devices/{dev.id}/protocol-runtime").status_code == 404
            assert client.post(f"/api/v1/devices/{dev.id}/verify-southbound").status_code == 404
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_independent_northbound_southbound_states_and_failed_read_rejection():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    seeded = _seed_industrial_setup(db)
    dev = seeded["device"]
    gw = seeded["gateway"]
    nozzle_sensor = seeded["sensors"][0]

    fake_redis = InMemoryRedis()
    patches = _patch_all_redis(fake_redis)

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1", role="SUPERADMIN", is_active=True)
    app.dependency_overrides[get_access_scope] = lambda: AccessScope(
        is_global=True, organization_id=None, tenant_id=None, role="SUPERADMIN"
    )
    client = TestClient(app)

    try:
        with (
            patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6],
            patch("app.modules.telemetry.services.mqtt_listener.SessionLocal", SessionLocal),
        ):
            # 1. Gateway reports southbound Modbus TCP failure over MQTT status topic while northbound MQTT is healthy
            hb_ok = MQTTListener.process_mqtt_heartbeat(
                device_id=dev.id,
                message_type="status",
                payload={
                    "southbound_status": "OFFLINE",
                    "southbound_protocol": "MODBUS_TCP",
                    "read_ok": False,
                    "host": "150.50.170.1",
                    "port": 502,
                    "unit_id": 1,
                    "error": "Modbus TCP connection timed out",
                },
            )
            assert hb_ok is True
            assert fake_redis.xlen(settings.telemetry_stream_name) == 0

            # Device & sensor last_seen/last_reading_at MUST NOT advance on failed read
            db.refresh(dev)
            db.refresh(nozzle_sensor)
            db.refresh(gw)
            assert dev.last_seen is None
            assert nozzle_sensor.last_reading_at is None
            assert gw.last_seen is not None

            rt1 = client.get(f"/api/v1/devices/{dev.id}/protocol-runtime").json()
            assert rt1["northbound_state"] == "ONLINE"
            assert rt1["southbound_state"] == "OFFLINE"
            assert rt1["connection_state"] == "SOUTHBOUND_OFFLINE"
            assert rt1["integration_verified"] is False
            assert rt1["southbound_details"]["failed_reads"] == 1

            # 2. Failed industrial read sent to telemetry topic or HTTP must be REJECTED (never persisted as measurement)
            bad_mqtt = MQTTListener.process_mqtt_telemetry(
                device_id=dev.id,
                payload={"sensor": "NOZZLE_TEMP", "value": None, "read_ok": False, "quality": "BAD", "error": "Exception 0x02"},
            )
            assert bad_mqtt is False
            assert fake_redis.xlen(settings.telemetry_stream_name) == 0

            bad_http = client.post(
                f"/api/v1/devices/{dev.id}/telemetry",
                headers={"X-Device-Key": dev.api_key},
                json={"sensor": "NOZZLE_TEMP", "value": 0.0, "read_ok": False, "quality": "BAD"},
            )
            assert bad_http.status_code == 422
            assert fake_redis.xlen(settings.telemetry_stream_name) == 0

            # 3. Valid Modbus TCP reading published via authenticated MQTT -> Stream -> Worker -> Influx -> Excel
            good_mqtt = MQTTListener.process_mqtt_telemetry(
                device_id=dev.id,
                payload={
                    "sensor": "NOZZLE_TEMP",
                    "value": 215.4,
                    "timestamp": "2026-12-18T06:30:00Z",
                    "event_id": "mb-evt-001",
                },
            )
            assert good_mqtt is True
            assert fake_redis.xlen(settings.telemetry_stream_name) == 1

            consumer = TelemetryStreamConsumer(
                "mb-e2e-worker",
                redis_client=fake_redis,
                blocking_redis_client=fake_redis,
            )
            worker = TelemetryWorker(consumer=consumer)
            worker.SessionLocal = SessionLocal

            written_records: list[dict] = []
            with (
                patch("app.modules.telemetry.services.telemetry_worker.InfluxWriter.write_batch", side_effect=written_records.extend),
                patch("app.modules.rules.engine.runner.RuleEngineRunner.evaluate_and_trigger"),
            ):
                messages = consumer.read()
                assert len(messages) == 1
                assert worker._process_single_message(messages[0][0], messages[0][1]) is True

            assert len(written_records) == 1
            assert written_records[0]["sensor_code"] == "NOZZLE_TEMP"
            assert written_records[0]["value"] == 215.4

            rt2 = client.get(f"/api/v1/devices/{dev.id}/protocol-runtime").json()
            assert rt2["northbound_state"] == "ONLINE"
            assert rt2["southbound_state"] == "ONLINE"
            assert rt2["connection_state"] == "ONLINE"
            assert rt2["integration_verified"] is True
            assert rt2["message_count"] == 1

            # Verify Excel report generation works on Modbus TCP telemetry
            xlsx_bytes = generate_telemetry_excel(
                {
                    "summary": {"Title": "Modbus TCP Telemetry Report"},
                    "readings": [
                        {
                            "timestamp": written_records[0]["timestamp"].isoformat(),
                            "device_id": written_records[0]["device_id"],
                            "sensor_code": written_records[0]["sensor_code"],
                            "sensor_name": written_records[0]["sensor_name"],
                            "value": written_records[0]["value"],
                            "unit": "°C",
                        }
                    ],
                    "sensor_stats": [],
                    "assets_summary": [],
                }
            )
            wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
            assert wb["Telemetry Readings"].max_row == 2
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_active_modbus_tcp_southbound_probe_does_not_create_measurements():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    seeded = _seed_industrial_setup(db)
    dev = seeded["device"]
    nozzle_sensor = seeded["sensors"][0]

    # Spin up a tiny real Modbus TCP responder on localhost
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    mb_port = int(srv.getsockname()[1])

    def _serve_once():
        conn, _ = srv.accept()
        with conn:
            req = conn.recv(64)
            if len(req) >= 12:
                tx_id, proto_id, _length, unit_id, fc = struct.unpack(">HHHBB", req[:8])
                pdu = struct.pack(">BBH", fc, 2, 2154)  # 1 holding register = 2154
                mbap = struct.pack(">HHHB", tx_id, proto_id, len(pdu) + 1, unit_id)
                conn.sendall(mbap + pdu)

    t = threading.Thread(target=_serve_once, daemon=True)
    t.start()

    fake_redis = InMemoryRedis()
    patches = _patch_all_redis(fake_redis)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1", role="SUPERADMIN", is_active=True)
    app.dependency_overrides[get_access_scope] = lambda: AccessScope(
        is_global=True, organization_id=None, tenant_id=None, role="SUPERADMIN"
    )
    client = TestClient(app)

    try:
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
            client.put(
                f"/api/v1/devices/{dev.id}/protocol-config",
                json={
                    "protocol": "MODBUS_TCP",
                    "communication_mode": "POLLING",
                    "config": {
                        "host": "127.0.0.1",
                        "port": mb_port,
                        "unit_id": 1,
                        "function_code": 3,
                        "polling_interval_sec": 5,
                        "uplink_protocol": "MQTT",
                    },
                },
            )
            probe_res = client.post(f"/api/v1/devices/{dev.id}/verify-southbound")
            assert probe_res.status_code == 200
            probe_body = probe_res.json()
            assert probe_body["connected"] is True
            assert probe_body["southbound_state"] == "ONLINE"
            assert probe_body["registers"] == [2154]

            # Active southbound probe must NOT enqueue telemetry or set sensor.last_reading_at
            assert fake_redis.xlen(settings.telemetry_stream_name) == 0
            db.refresh(nozzle_sensor)
            assert nozzle_sensor.last_reading_at is None
    finally:
        srv.close()
        app.dependency_overrides.clear()
        db.close()
