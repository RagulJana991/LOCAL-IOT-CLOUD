"""Unit and integration tests for protocol-aware gateway connection verification."""

from datetime import datetime, timedelta, timezone
import socket
import struct
import sys
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.mysql import CHAR as MYSQL_CHAR
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.access_scope import AccessScope, get_access_scope
from app.core.auth import get_current_user
from app.database.base import Base
from app.database.session import get_db
import app.shared.services.hard_delete  # noqa: F401 - register all ORM models
from app.main import app
from app.modules.gateways.models.gateway import Gateway
from app.modules.gateways.schemas.gateway import GatewayVerifyRequest
from app.modules.gateways.services.connection_verifier import (
    _modbus_crc16,
    lookup_ip_by_mac,
    normalize_mac,
    verify_gateway_connection,
    verify_pre_save_gateway_config,
    verify_saved_gateway,
)
from app.modules.gateways.services.gateway_service import GatewayService
from app.modules.organizations.models.organization import Organization
from app.modules.projects.models.project import Project
from app.modules.tenants.models.tenant import Tenant


@compiles(MYSQL_CHAR, "sqlite")
def _compile_mysql_char_sqlite(element, compiler, **kw):
    return f"CHAR({element.length})"


def _make_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    return SessionLocal()


def _create_gateway(
    db,
    *,
    code="GW1",
    protocol="MQTT",
    status="ACTIVE",
    is_active=True,
    last_seen=None,
    ip_address=None,
):
    org = Organization(name="Org", code=f"ORG_{code}", email=f"org_{code}@example.com", status="ACTIVE")
    db.add(org)
    db.flush()
    tenant = Tenant(
        organization_id=org.id,
        name="Tenant",
        code=f"TEN_{code}",
        email=f"ten_{code}@example.com",
        status="ACTIVE",
    )
    db.add(tenant)
    db.flush()
    project = Project(tenant_id=tenant.id, name="Proj", code=f"PRJ_{code}", status="ACTIVE")
    db.add(project)
    db.flush()
    gateway = Gateway(
        project_id=project.id,
        code=code,
        name=f"Gateway {code}",
        protocol=protocol,
        status=status,
        is_active=is_active,
        last_seen=last_seen,
        ip_address=ip_address,
    )
    db.add(gateway)
    db.commit()
    db.refresh(gateway)
    return org, tenant, project, gateway


def test_normalize_mac_formats():
    assert normalize_mac("00-1B-44-11-3A-B7") == "00:1b:44:11:3a:b7"
    assert normalize_mac("001B.4411.3AB7") == "00:1b:44:11:3a:b7"
    assert normalize_mac("invalid-mac") is None


def test_lookup_ip_by_mac_parses_arp_output():
    sample_arp = (
        "Interface: 192.168.1.10 --- 0x5\n"
        "  Internet Address      Physical Address      Type\n"
        "  192.168.1.100         00-1b-44-11-3a-b7     dynamic\n"
    )
    with patch("subprocess.run") as mock_run:
        mock_run.return_value.stdout = sample_arp
        assert lookup_ip_by_mac("00:1B:44:11:3A:B7") == "192.168.1.100"


def test_openapi_exposes_gateway_verify_routes():
    paths = app.openapi()["paths"]
    assert "/api/v1/gateways/{gateway_id}/verify-connection" in paths
    assert "/api/v1/projects/{project_id}/gateways/verify-connection" in paths


def test_inactive_gateway_returns_disabled():
    db = _make_session()
    _, _, _, gateway = _create_gateway(db, protocol="MQTT", status="INACTIVE", is_active=True)
    res = verify_saved_gateway(db, gateway)
    assert res.gateway_id == str(gateway.id)
    assert res.connected is False
    assert res.connection_status == "DISABLED"
    assert res.administrative_status == "INACTIVE"


def test_mqtt_awaiting_heartbeat_does_not_probe_gateway_port_8883_and_does_not_mutate_last_seen():
    db = _make_session()
    _, _, _, gateway = _create_gateway(db, code="VES-MQTT-01", protocol="MQTT", status="ACTIVE", ip_address="150.50.170.1")

    def fake_probe(host, port, timeout=1.0):
        assert host != "150.50.170.1", "Must never probe port 8883 on edge gateway"
        return 1.2

    with (
        patch("app.modules.gateways.services.connection_verifier._probe_tcp_port", side_effect=fake_probe),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_activity", return_value=None),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_auth_failure", return_value=None),
        patch("app.modules.gateways.services.connection_verifier._check_worker_heartbeat", return_value=True),
    ):
        res = GatewayService().verify_connection(db, str(gateway.id))

    assert res.gateway_id == str(gateway.id)
    assert res.protocol == "MQTT"
    assert res.connected is False
    assert res.connection_status == "AWAITING_HEARTBEAT"
    assert res.last_seen is None
    assert res.broker_reachable is True
    assert res.message == "Gateway registered. Awaiting authenticated MQTT communication."
    db.refresh(gateway)
    assert gateway.last_seen is None


def test_mqtt_distinguishes_gateway_heartbeat_from_associated_device_telemetry():
    db = _make_session()
    _, _, _, gateway = _create_gateway(db, protocol="MQTT", status="ACTIVE")
    recent_iso = (datetime.now(timezone.utc) - timedelta(seconds=20)).isoformat()

    def fake_activity_device(_gw_id, _proto, *, scope=None):
        if scope == "device":
            return {"timestamp": recent_iso, "event_type": "telemetry", "device_id": "dev-1", "scope": "device"}
        return None

    with (
        patch("app.modules.gateways.services.connection_verifier._probe_tcp_port", return_value=0.8),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_activity", side_effect=fake_activity_device),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_auth_failure", return_value=None),
        patch("app.modules.gateways.services.connection_verifier._check_worker_heartbeat", return_value=True),
    ):
        dev_res = verify_saved_gateway(db, gateway)

    assert dev_res.connected is True
    assert dev_res.connection_status == "ONLINE"
    assert dev_res.details["evidence_scope"] == "associated_device_telemetry"
    assert dev_res.details["gateway_session_verified"] is False
    assert dev_res.details["associated_device_activity_verified"] is True

    def fake_activity_gateway(_gw_id, _proto, *, scope=None):
        if scope == "gateway":
            return {"timestamp": recent_iso, "event_type": "heartbeat", "scope": "gateway"}
        return None

    with (
        patch("app.modules.gateways.services.connection_verifier._probe_tcp_port", return_value=0.8),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_activity", side_effect=fake_activity_gateway),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_auth_failure", return_value=None),
        patch("app.modules.gateways.services.connection_verifier._check_worker_heartbeat", return_value=True),
    ):
        gw_res = verify_saved_gateway(db, gateway)

    assert gw_res.connected is True
    assert gw_res.connection_status == "ONLINE"
    assert gw_res.details["gateway_session_verified"] is True


def test_mqtt_offline_when_stale_and_auth_failed_when_rejected():
    db = _make_session()
    stale_naive = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(tzinfo=None)
    _, _, _, gateway = _create_gateway(db, protocol="MQTT", status="ACTIVE", last_seen=stale_naive)

    with (
        patch("app.modules.gateways.services.connection_verifier._probe_tcp_port", return_value=0.9),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_activity", return_value=None),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_auth_failure", return_value=None),
        patch("app.modules.gateways.services.connection_verifier._check_worker_heartbeat", return_value=True),
    ):
        offline_res = verify_saved_gateway(db, gateway)

    assert offline_res.connected is False
    assert offline_res.connection_status == "OFFLINE"

    recent_fail = datetime.now(timezone.utc).isoformat()
    with (
        patch("app.modules.gateways.services.connection_verifier._probe_tcp_port", return_value=0.9),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_activity", return_value=None),
        patch(
            "app.modules.gateways.services.connection_verifier.get_gateway_auth_failure",
            return_value={"timestamp": recent_fail, "reason": "Bad username or password"},
        ),
        patch("app.modules.gateways.services.connection_verifier._check_worker_heartbeat", return_value=True),
    ):
        auth_res = verify_saved_gateway(db, gateway)

    assert auth_res.connected is False
    assert auth_res.connection_status == "AUTH_FAILED"


def test_http_verification_checks_recent_activity_and_does_not_mutate_last_seen():
    db = _make_session()
    _, _, _, gateway = _create_gateway(db, protocol="HTTP", status="ACTIVE")

    with (
        patch("app.modules.gateways.services.connection_verifier.get_gateway_activity", return_value=None),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_auth_failure", return_value=None),
    ):
        awaiting = verify_saved_gateway(db, gateway)
    assert awaiting.connected is False
    assert awaiting.connection_status == "AWAITING_HEARTBEAT"

    recent_iso = (datetime.now(timezone.utc) - timedelta(seconds=15)).isoformat()
    with (
        patch(
            "app.modules.gateways.services.connection_verifier.get_gateway_activity",
            return_value={"timestamp": recent_iso, "event_type": "telemetry", "device_id": "dev-1", "scope": "device"},
        ),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_auth_failure", return_value=None),
    ):
        online = GatewayService().verify_connection(db, str(gateway.id))

    assert online.connected is True
    assert online.connection_status == "ONLINE"
    assert online.last_seen is not None
    # Clicking verify connection must NOT write gateway.last_seen in DB
    db.refresh(gateway)
    assert gateway.last_seen is None


def test_coap_udp_exchange_and_not_configured():
    db = _make_session()
    _, _, _, unconfigured_gw = _create_gateway(db, code="COAP0", protocol="COAP", status="ACTIVE")
    res_unconf = verify_saved_gateway(db, unconfigured_gw)
    assert res_unconf.connected is False
    assert res_unconf.connection_status == "NOT_CONFIGURED"

    _, _, _, configured_gw = _create_gateway(db, code="COAP1", protocol="COAP", status="ACTIVE", ip_address="127.0.0.1")
    with patch(
        "app.modules.gateways.services.connection_verifier._perform_coap_exchange",
        return_value=(69, "2.05 Content", 3.4),
    ):
        res_ok = verify_saved_gateway(db, configured_gw)

    assert res_ok.connected is True
    assert res_ok.connection_status == "ONLINE"
    assert res_ok.reachable_port == 5683
    assert res_ok.latency_ms == 3.4


def test_websocket_active_session_direction_and_auth_failure():
    db = _make_session()
    _, _, _, gateway = _create_gateway(db, protocol="WEBSOCKET", status="ACTIVE")

    with (
        patch(
            "app.modules.gateways.services.connection_verifier.get_active_ws_sessions",
            return_value=[{"session_id": "s1", "direction": "inbound"}],
        ),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_activity", return_value=None),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_auth_failure", return_value=None),
    ):
        inbound_res = verify_saved_gateway(
            db,
            gateway,
            GatewayVerifyRequest(protocol="WEBSOCKET", direction="inbound"),
        )
    assert inbound_res.connected is True
    assert inbound_res.connection_status == "ONLINE"

    with (
        patch("app.modules.gateways.services.connection_verifier.get_active_ws_sessions", return_value=[]),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_activity", return_value=None),
        patch("app.modules.gateways.services.connection_verifier.get_gateway_auth_failure", return_value=None),
        patch(
            "app.modules.gateways.services.connection_verifier._perform_websocket_handshake",
            side_effect=RuntimeError("HTTP 401 Unauthorized"),
        ),
    ):
        auth_err = verify_saved_gateway(
            db,
            gateway,
            GatewayVerifyRequest(protocol="WEBSOCKET", direction="outbound", endpoint_url="ws://127.0.0.1:8083/ws"),
        )
    assert auth_err.connected is False
    assert auth_err.connection_status == "AUTH_FAILED"


def test_modbus_tcp_connects_reads_register_and_handles_not_configured():
    unconfigured = verify_pre_save_gateway_config(GatewayVerifyRequest(protocol="MODBUS_TCP"))
    assert unconfigured.connected is False
    assert unconfigured.connection_status == "NOT_CONFIGURED"

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def serve_modbus_once():
            srv.settimeout(2.0)
            conn, _ = srv.accept()
            with conn:
                req = conn.recv(64)
                tx_id, proto_id, _length, unit_id, fc, _addr, qty = struct.unpack(">HHHBBHH", req[:12])
                payload = struct.pack(f">BB{qty}H", fc, qty * 2, *[42 + i for i in range(qty)])
                resp = struct.pack(">HHHB", tx_id, proto_id, 1 + len(payload), unit_id) + payload
                conn.sendall(resp)

        t = threading.Thread(target=serve_modbus_once, daemon=True)
        t.start()
        try:
            res = verify_gateway_connection(
                GatewayVerifyRequest(
                    ip_address="127.0.0.1",
                    protocol="MODBUS_TCP",
                    port=port,
                    unit_id=1,
                    register_address=10,
                    register_count=2,
                )
            )
        finally:
            t.join(timeout=2.0)

    assert res.connected is True
    assert res.connection_status == "ONLINE"
    assert res.details["registers"] == [42, 43]
    assert res.reachable_port == port


def test_modbus_rtu_not_configured_not_supported_and_serial_read():
    unconf = verify_pre_save_gateway_config(GatewayVerifyRequest(protocol="MODBUS_RTU"))
    assert unconf.connected is False
    assert unconf.connection_status == "NOT_CONFIGURED"

    without_pyserial = verify_pre_save_gateway_config(
        GatewayVerifyRequest(protocol="MODBUS_RTU", serial_port="COM3")
    )
    assert without_pyserial.connected is False
    assert without_pyserial.connection_status == "NOT_SUPPORTED"

    body = struct.pack(">BBBH", 1, 0x03, 2, 291)
    rtu_resp = body + struct.pack("<H", _modbus_crc16(body))

    fake_serial_conn = MagicMock()
    fake_serial_conn.__enter__.return_value = fake_serial_conn
    fake_serial_conn.read.return_value = rtu_resp
    fake_serial_mod = SimpleNamespace(Serial=MagicMock(return_value=fake_serial_conn))

    with (
        patch.dict(sys.modules, {"serial": fake_serial_mod}),
        patch("os.path.exists", return_value=True),
    ):
        res = verify_gateway_connection(
            GatewayVerifyRequest(
                protocol="MODBUS_RTU",
                serial_port="COM3",
                baudrate=9600,
                unit_id=1,
                register_address=0,
                register_count=1,
            )
        )

    assert res.connected is True
    assert res.connection_status == "ONLINE"
    assert res.details["registers"] == [291]


def test_opc_ua_not_configured_not_supported_and_session_read():
    unconf = verify_pre_save_gateway_config(GatewayVerifyRequest(protocol="OPC_UA"))
    assert unconf.connected is False
    assert unconf.connection_status == "NOT_CONFIGURED"

    not_supported = verify_pre_save_gateway_config(
        GatewayVerifyRequest(protocol="OPC_UA", ip_address="127.0.0.1")
    )
    assert not_supported.connected is False
    assert not_supported.connection_status == "NOT_SUPPORTED"

    class FakeNode:
        async def read_value(self):
            return "2026-12-16T06:00:00Z"

    class FakeClient:
        def __init__(self, url, timeout=3.0):
            self.url = url

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def get_node(self, node_id):
            return FakeNode()

    fake_asyncua = SimpleNamespace(Client=FakeClient)

    with patch.dict(sys.modules, {"asyncua": fake_asyncua}):
        res = verify_gateway_connection(
            GatewayVerifyRequest(
                protocol="OPC_UA",
                ip_address="127.0.0.1",
                port=4840,
                node_id="ns=2;s=Temperature",
            )
        )

    assert res.connected is True
    assert res.connection_status == "ONLINE"
    assert res.details["node_id"] == "ns=2;s=Temperature"
    assert res.details["value"] == "2026-12-16T06:00:00Z"


def test_rejects_arbitrary_external_and_mismatched_saved_hosts():
    blocked_metadata = verify_pre_save_gateway_config(
        GatewayVerifyRequest(protocol="MODBUS_TCP", ip_address="169.254.169.254")
    )
    assert blocked_metadata.connected is False
    assert blocked_metadata.connection_status == "INVALID_INPUT"

    blocked_public = verify_pre_save_gateway_config(
        GatewayVerifyRequest(protocol="MODBUS_TCP", ip_address="8.8.8.8")
    )
    assert blocked_public.connected is False
    assert blocked_public.connection_status == "INVALID_INPUT"

    db = _make_session()
    _, _, _, saved_gw = _create_gateway(db, protocol="MODBUS_TCP", status="ACTIVE", ip_address="192.168.1.50")
    mismatched = verify_saved_gateway(
        db,
        saved_gw,
        GatewayVerifyRequest(protocol="MODBUS_TCP", ip_address="192.168.1.99"),
    )
    assert mismatched.connected is False
    assert mismatched.connection_status == "INVALID_INPUT"


def test_api_endpoints_enforce_auth_and_return_verification_payload():
    db = _make_session()
    org, _, project, gateway = _create_gateway(db, code="VES-MQTT-01", protocol="MQTT", status="ACTIVE")

    def override_db():
        yield db

    # 1. Unauthenticated request must fail with 401
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            unauth = client.post(f"/api/v1/gateways/{gateway.id}/verify-connection")
            assert unauth.status_code == 401

        # 2. Authenticated tenant-scoped user succeeds on both endpoints
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="u1", role="Org Admin")
        app.dependency_overrides[get_access_scope] = lambda: AccessScope(
            is_global=False,
            organization_id=org.id,
            tenant_id=None,
            role="Org Admin",
        )

        with (
            patch("app.modules.gateways.services.connection_verifier._probe_tcp_port", return_value=1.0),
            patch("app.modules.gateways.services.connection_verifier.get_gateway_activity", return_value=None),
            patch("app.modules.gateways.services.connection_verifier.get_gateway_auth_failure", return_value=None),
            patch("app.modules.gateways.services.connection_verifier._check_worker_heartbeat", return_value=True),
            TestClient(app) as client,
        ):
            saved_resp = client.post(f"/api/v1/gateways/{gateway.id}/verify-connection")
            assert saved_resp.status_code == 200
            body = saved_resp.json()
            assert body["gateway_id"] == str(gateway.id)
            assert body["protocol"] == "MQTT"
            assert body["connected"] is False
            assert body["connection_status"] == "AWAITING_HEARTBEAT"
            assert body["last_seen"] is None
            assert body["broker_reachable"] is True

            presave_resp = client.post(
                f"/api/v1/projects/{project.id}/gateways/verify-connection",
                json={"protocol": "MQTT", "ip_address": "150.50.170.1"},
            )
            assert presave_resp.status_code == 200
            pre_body = presave_resp.json()
            assert pre_body["connected"] is False
            assert pre_body["connection_status"] == "AWAITING_HEARTBEAT"
            assert pre_body["broker_reachable"] is True

            # 3. Cross-tenant access must be rejected (403/404)
            app.dependency_overrides[get_access_scope] = lambda: AccessScope(
                is_global=False,
                organization_id="other-org-id",
                tenant_id=None,
                role="Org Admin",
            )
            cross_tenant = client.post(f"/api/v1/gateways/{gateway.id}/verify-connection")
            assert cross_tenant.status_code in (403, 404)
    finally:
        app.dependency_overrides.clear()
