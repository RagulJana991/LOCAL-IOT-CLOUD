"""Regression tests for Redis Stream reliability, worker health, and telemetry delivery."""

import json
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine, event
from sqlalchemy.dialects.mysql import CHAR as MYSQL_CHAR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config.settings import settings
from app.database.base import Base
import app.shared.services.hard_delete  # noqa: F401 - register all ORM models
from app.database.redis import (
    create_blocking_stream_redis_client,
    get_redis_client,
    get_stream_redis_client,
)
from app.modules.devices.models.device import Device
from app.modules.gateways.models.gateway import Gateway
from app.modules.organizations.models.organization import Organization
from app.modules.projects.models.project import Project
from app.modules.sensors.models.sensor import Sensor
from app.modules.telemetry.services.mqtt_listener import MQTTListener
from app.modules.telemetry.services.stream_consumer import TelemetryStreamConsumer
from app.modules.telemetry.services.telemetry_worker import TelemetryWorker
from app.modules.tenants.models.tenant import Tenant
from app.workers.healthcheck import main as healthcheck_main
from app.workers.heartbeat import WorkerHeartbeat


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


def _seed_virtual_printer(db):
    org = Organization(code="ORG_VES", name="VES Org", email="ves@example.com", status="ACTIVE")
    db.add(org)
    db.flush()
    tenant = Tenant(
        organization_id=org.id,
        code="TEN_VES",
        name="VES Tenant",
        email="ten_ves@example.com",
        status="ACTIVE",
    )
    db.add(tenant)
    db.flush()
    project = Project(tenant_id=tenant.id, code="PRJ_VES", name="VES Project", status="ACTIVE")
    db.add(project)
    db.flush()
    gateway = Gateway(
        id="c4f267f7-e605-4c7f-b0c1-e1ee9164e1cb",
        project_id=project.id,
        code="VES-MQTT-01",
        name="VES Gateway",
        protocol="MQTT",
        status="ACTIVE",
    )
    db.add(gateway)
    db.flush()
    device = Device(
        id="ec27ba29-67a7-410a-b2c5-5357801a048b",
        gateway_id=gateway.id,
        code="VES-3DP-001",
        name="VIRTUAL 3D PRINTER",
        status="ACTIVE",
    )
    db.add(device)
    db.flush()
    sensor = Sensor(
        device_id=device.id,
        code="NOZZLE_TEMP",
        name="Nozzle Temp",
        sensor_type="TEMPERATURE",
        data_type="number",
        status="ACTIVE",
    )
    db.add(sensor)
    db.commit()
    return str(gateway.id), str(device.id), str(sensor.code)


def test_blocking_stream_timeout_exceeds_block_period():
    general_client = get_redis_client()
    stream_client = get_stream_redis_client()

    assert general_client is not stream_client
    stream_timeout = stream_client.connection_pool.connection_kwargs["socket_timeout"]
    assert stream_timeout > (settings.telemetry_block_ms / 1000.0)
    assert stream_timeout == settings.telemetry_stream_socket_timeout_seconds

    custom_client = create_blocking_stream_redis_client(block_ms=12000)
    assert custom_client.connection_pool.connection_kwargs["socket_timeout"] > 12.0


def test_idle_redis_stream_returns_empty_without_timeout_error():
    fast_redis = MagicMock()
    blocking_redis = MagicMock()
    blocking_redis.connection_pool = SimpleNamespace(connection_kwargs={"socket_timeout": 10.0})
    blocking_redis.xreadgroup.return_value = []  # Idle empty read

    consumer = TelemetryStreamConsumer(
        "test-consumer",
        redis_client=fast_redis,
        blocking_redis_client=blocking_redis,
    )
    assert consumer.read() == []

    blocking_redis.xreadgroup.return_value = None
    assert consumer.read() == []
    fast_redis.xgroup_create.assert_called_once()


def test_telemetry_worker_processes_and_acknowledges_message():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    gateway_id, device_id, _ = _seed_virtual_printer(db)
    db.close()

    fast_redis = MagicMock()
    blocking_redis = MagicMock()
    blocking_redis.connection_pool = SimpleNamespace(connection_kwargs={"socket_timeout": 10.0})

    envelope = {
        "event_id": "evt-1",
        "gateway_ctx": gateway_id,
        "source": "MQTT",
        "payload": {
            "device": device_id,
            "sensor": "NOZZLE_TEMP",
            "value": 215.5,
            "timestamp": "2026-12-16T09:00:00Z",
        },
    }
    consumer = TelemetryStreamConsumer(
        "worker-1",
        redis_client=fast_redis,
        blocking_redis_client=blocking_redis,
    )
    worker = TelemetryWorker(consumer=consumer)
    worker.SessionLocal = SessionLocal

    with (
        patch("app.modules.telemetry.services.telemetry_worker.get_redis_client", return_value=fast_redis),
        patch("app.modules.telemetry.services.telemetry_worker.InfluxWriter.write_batch") as mock_influx,
        patch("app.modules.rules.engine.runner.RuleEngineRunner.evaluate_and_trigger"),
    ):
        ok = worker._process_single_message("1700000000000-0", envelope)

    assert ok is True
    mock_influx.assert_called_once()
    fast_redis.xack.assert_called_once_with(settings.telemetry_stream_name, settings.telemetry_consumer_group, "1700000000000-0")
    fast_redis.publish.assert_called_once()
    channel, raw_msg = fast_redis.publish.call_args[0]
    assert channel == f"telemetry:stream:{device_id}"
    assert json.loads(raw_msg)["sensor_code"] == "NOZZLE_TEMP"


def test_worker_restart_reclaims_and_acknowledges_pending_messages():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    gateway_id, device_id, _ = _seed_virtual_printer(db)
    db.close()

    fast_redis = MagicMock()
    blocking_redis = MagicMock()
    blocking_redis.connection_pool = SimpleNamespace(connection_kwargs={"socket_timeout": 10.0})
    blocking_redis.xreadgroup.return_value = []

    stale_envelope = {
        "event_id": "evt-stale-1",
        "gateway_ctx": gateway_id,
        "source": "MQTT",
        "payload": {
            "device": device_id,
            "sensor": "NOZZLE_TEMP",
            "value": 205.0,
            "timestamp": "2026-12-16T09:01:00Z",
        },
    }
    encoded = json.dumps(stale_envelope)
    fast_redis.xautoclaim.return_value = ("0-0", [("1700000000001-0", {"data": encoded})], [])

    consumer = TelemetryStreamConsumer(
        "restarted-worker",
        redis_client=fast_redis,
        blocking_redis_client=blocking_redis,
    )
    worker = TelemetryWorker(consumer=consumer)
    worker.SessionLocal = SessionLocal

    stop_event = threading.Event()
    stop_event.set()  # Run recovery at startup and exit loop cleanly

    with (
        patch("app.modules.telemetry.services.telemetry_worker.get_redis_client", return_value=fast_redis),
        patch("app.modules.telemetry.services.telemetry_worker.InfluxWriter.write_batch") as mock_influx,
        patch("app.modules.rules.engine.runner.RuleEngineRunner.evaluate_and_trigger"),
    ):
        worker.run(stop_event=stop_event)

    fast_redis.xautoclaim.assert_called_once()
    mock_influx.assert_called_once()
    fast_redis.xack.assert_called_once_with(settings.telemetry_stream_name, settings.telemetry_consumer_group, "1700000000001-0")


def test_worker_health_monitoring_detects_healthy_stalled_redis_error_and_unhealthy(tmp_path):
    health_file = tmp_path / "telemetry-worker.health.json"
    redis_ok = MagicMock()
    redis_ok.ping.return_value = True

    hb = WorkerHeartbeat("telemetry-worker", redis_client=redis_ok, health_file=health_file)
    hb.beat(processed=True)

    healthy, report = WorkerHeartbeat.check_health(
        "telemetry-worker",
        max_stall_seconds=30.0,
        redis_client=redis_ok,
        health_file=health_file,
    )
    assert healthy is True
    assert report["process_alive"] is True
    assert report["loop_ready"] is True
    assert report["redis_connected"] is True

    # Stalled worker (no loop progress within max_stall_seconds)
    stalled_data = json.loads(health_file.read_text(encoding="utf-8"))
    stalled_data["last_progress_ts"] = time.time() - 120.0
    health_file.write_text(json.dumps(stalled_data), encoding="utf-8")

    stalled_ok, stalled_report = WorkerHeartbeat.check_health(
        "telemetry-worker",
        max_stall_seconds=10.0,
        redis_client=redis_ok,
        health_file=health_file,
    )
    assert stalled_ok is False
    assert stalled_report["process_alive"] is True
    assert stalled_report["loop_ready"] is False

    # Explicit unhealthy state
    hb.mark_unhealthy("Redis connection lost")
    unhealthy_ok, unhealthy_report = WorkerHeartbeat.check_health(
        "telemetry-worker",
        redis_client=redis_ok,
        health_file=health_file,
    )
    assert unhealthy_ok is False
    assert unhealthy_report["state"] == "unhealthy"
    assert unhealthy_report["last_error"] == "Redis connection lost"

    # CLI healthcheck returns exit code 0 when healthy and 1 when unhealthy
    hb.beat()
    with patch("app.workers.healthcheck.WorkerHeartbeat.check_health", return_value=(True, {"healthy": True})):
        assert healthcheck_main(["telemetry-worker"]) == 0
    with patch("app.workers.healthcheck.WorkerHeartbeat.check_health", return_value=(False, {"healthy": False})):
        assert healthcheck_main(["telemetry-worker"]) == 1


def test_end_to_end_mqtt_to_stream_to_worker_influx_pubsub():
    SessionLocal = _make_session_factory()
    db = SessionLocal()
    gateway_id, device_id, _ = _seed_virtual_printer(db)
    db.close()

    in_memory_stream: list[tuple[str, dict]] = []
    published_messages: list[tuple[str, str]] = []
    cached_latest: dict[str, str] = {}

    fake_redis = MagicMock()

    def fake_xadd(name, fields, maxlen=None, approximate=True):
        msg_id = f"1700000000100-{len(in_memory_stream)}"
        in_memory_stream.append((msg_id, fields))
        return msg_id

    def fake_xreadgroup(groupname, consumername, streams, count=50, block=5000):
        if not in_memory_stream:
            return []
        batch = list(in_memory_stream)
        in_memory_stream.clear()
        return [(settings.telemetry_stream_name, batch)]

    fake_redis.xadd.side_effect = fake_xadd
    fake_redis.xreadgroup.side_effect = fake_xreadgroup
    fake_redis.publish.side_effect = lambda ch, msg: published_messages.append((ch, msg))
    fake_redis.set.side_effect = lambda k, v: cached_latest.__setitem__(k, v)
    fake_redis.ping.return_value = True

    with (
        patch("app.modules.telemetry.services.mqtt_listener.SessionLocal", SessionLocal),
        patch("app.database.redis.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.services.queue_manager.get_redis_client", return_value=fake_redis),
        patch("app.modules.licensing.services.telemetry_limiter.check_telemetry_limits", return_value=True),
        patch("app.modules.gateways.services.connection_verifier.get_redis_client", return_value=fake_redis),
    ):
        enqueued = MQTTListener.process_mqtt_telemetry(
            device_id=device_id,
            payload={"sensor": "NOZZLE_TEMP", "value": 212.4, "timestamp": "2026-12-16T09:05:00Z"},
        )
    assert enqueued is True
    assert len(in_memory_stream) == 1

    consumer = TelemetryStreamConsumer(
        "e2e-worker",
        redis_client=fake_redis,
        blocking_redis_client=fake_redis,
    )
    worker = TelemetryWorker(consumer=consumer)
    worker.SessionLocal = SessionLocal

    messages = consumer.read()
    assert len(messages) == 1
    msg_id, envelope = messages[0]

    written_batches = []
    with (
        patch("app.modules.telemetry.services.telemetry_worker.get_redis_client", return_value=fake_redis),
        patch("app.modules.telemetry.services.telemetry_worker.InfluxWriter.write_batch", side_effect=written_batches.append),
        patch("app.modules.rules.engine.runner.RuleEngineRunner.evaluate_and_trigger"),
    ):
        processed = worker._process_single_message(msg_id, envelope)

    assert processed is True
    assert len(written_batches) == 1
    assert written_batches[0][0]["device_id"] == device_id
    assert written_batches[0][0]["sensor_code"] == "NOZZLE_TEMP"
    assert written_batches[0][0]["value"] == 212.4
    fast_ack = fake_redis.xack.call_args[0]
    assert fast_ack == (settings.telemetry_stream_name, settings.telemetry_consumer_group, msg_id)
    assert len(published_messages) == 1
    assert published_messages[0][0] == f"telemetry:stream:{device_id}"
    assert f"telemetry:latest:{device_id}:NOZZLE_TEMP" in cached_latest

    verify_db = SessionLocal()
    refreshed_gw = verify_db.get(Gateway, gateway_id)
    refreshed_dev = verify_db.get(Device, device_id)
    assert refreshed_gw.last_seen is not None
    assert refreshed_dev.last_seen is not None
    verify_db.close()
