"""
app/modules/telemetry/services/mqtt_listener.py

MQTT Listener background process.
Subscribes to authenticated device telemetry topics, validates incoming payloads,
resolves gateway context from server DB, and enqueues to Redis.
"""

from datetime import datetime, timezone
import json
import logging
import threading

import paho.mqtt.client as mqtt
from sqlalchemy import select

from app.config.settings import settings
from app.core.mqtt_client_factory import create_mqtt_client
from app.database.session import SessionLocal
from app.modules.devices.models.device import Device
from app.modules.gateways.models.gateway import Gateway
from app.modules.gateways.services.connection_verifier import record_gateway_activity
from app.modules.sensors.models.sensor import Sensor
from app.modules.telemetry.services.mqtt_topic_parser import MqttTopicParser
from app.modules.telemetry.services.payload_validator import PayloadValidator
from app.modules.telemetry.services.queue_manager import QueueManager

logger = logging.getLogger(__name__)


class MQTTListener:
    """
    Background subscriber service for the Mosquitto MQTT broker.
    Listens on 'localiot/v1/devices/+/telemetry' topics with QoS 1.
    """

    def __init__(self):
        self.client = create_mqtt_client(client_id=settings.mqtt_client_id)

        # Configure callbacks
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.on_disconnect = self._on_disconnect

        self._thread = None
        self._stop_event = threading.Event()
        self.is_connected = False
        self.last_error: str | None = None

    def _on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            self.is_connected = True
            self.last_error = None
            logger.info("Successfully connected to MQTT Broker.")
            # Subscribe to standardized telemetry and status/heartbeat topics with QoS 1
            for topic_pattern in (
                "localiot/v1/devices/+/telemetry",
                "localiot/v1/devices/+/status",
                "localiot/v1/devices/+/responses",
            ):
                self.client.subscribe(topic_pattern, qos=1)
                logger.info(f"Subscribed to topic pattern: {topic_pattern} (QoS 1)")
        else:
            self.is_connected = False
            self.last_error = f"MQTT connection failed with code: {rc}"
            logger.error(self.last_error)

    def _on_disconnect(self, client, userdata, rc):
        self.is_connected = False
        if rc != 0:
            self.last_error = f"Disconnected from MQTT Broker (code: {rc})"
        logger.warning(f"Disconnected from MQTT Broker (code: {rc}).")

    def _on_message(self, client, userdata, msg):
        """On receiving an ingestion or status payload."""
        try:
            # 1. Parse standardized MQTT topic
            topic = MqttTopicParser.parse(msg.topic)
            raw_text = msg.payload.decode("utf-8").strip()
            raw_payload = json.loads(raw_text) if raw_text.startswith("{") else {"raw": raw_text}

            if topic.message_type == "telemetry":
                self.process_mqtt_telemetry(device_id=topic.device_id, payload=raw_payload)
            elif topic.message_type in ("status", "responses"):
                self.process_mqtt_heartbeat(
                    device_id=topic.device_id,
                    message_type=topic.message_type,
                    payload=raw_payload,
                )

        except Exception as e:
            logger.error(f"Failed processing MQTT payload on topic {msg.topic}: {e}")

    @staticmethod
    def process_mqtt_telemetry(*, device_id: str, payload: dict) -> bool:
        """
        Processes and validates MQTT telemetry using strict DB verification.
        Closes DB session immediately when finished.
        """
        db = SessionLocal()
        try:
            # 1. Device and Gateway MUST exist and be ACTIVE/TRIAL
            device = db.get(Device, device_id)
            if not device or not device.is_active or (device.status or "").upper() not in ("ACTIVE", "TRIAL"):
                logger.warning(f"MQTT telemetry rejected: Device {device_id} not found or inactive.")
                return False

            gateway = db.get(Gateway, device.gateway_id)
            if not gateway or not gateway.is_active or (gateway.status or "").upper() not in ("ACTIVE", "TRIAL"):
                logger.warning(f"MQTT telemetry rejected: Gateway {device.gateway_id} not found or inactive.")
                return False

            # 2. Reject failed industrial reads so they are NEVER persisted as sensor measurements
            from app.modules.telemetry.services.telemetry_ingest_service import TelemetryIngestService
            failed_read, fail_reason = TelemetryIngestService.is_failed_industrial_read(
                value=payload.get("value"),
                read_ok=payload.get("read_ok"),
                quality=payload.get("quality"),
                status_str=payload.get("status"),
            )
            if failed_read:
                err_detail = str(payload.get("error") or fail_reason or "Failed industrial device read.")
                logger.warning(f"MQTT telemetry rejected (failed read) for device {device.id}: {err_detail}")
                if (device.connectivity_protocol or "").upper() in {"MODBUS_TCP", "MODBUS_RTU", "OPC_UA"} or (
                    device.management_method or ""
                ).upper() == "GATEWAY_MANAGED":
                    TelemetryIngestService.record_southbound_status(
                        db,
                        device,
                        southbound_protocol=payload.get("southbound_protocol") or device.connectivity_protocol,
                        state=str(payload.get("southbound_status") or "ERROR"),
                        read_ok=False,
                        host=payload.get("host"),
                        port=payload.get("port"),
                        unit_id=payload.get("unit_id"),
                        error=err_detail,
                        advance_northbound=True,
                        uplink_protocol="MQTT",
                    )
                else:
                    TelemetryIngestService.record_device_error(
                        device.id,
                        source="MQTT",
                        error=err_detail,
                        gateway_id=gateway.id,
                    )
                return False

            # 3. Extract sensor code from payload
            sensor_code = payload.get("sensor")
            if not sensor_code:
                logger.warning(f"MQTT telemetry rejected: Missing sensor code in payload for device {device_id}.")
                return False

            # 4. Sensor MUST belong to Device and be ACTIVE
            sensor = db.scalar(
                select(Sensor).where(
                    Sensor.device_id == device.id,
                    Sensor.code == sensor_code,
                    Sensor.is_active.is_(True),
                    Sensor.status.in_(("ACTIVE", "TRIAL")),
                )
            )
            if not sensor:
                logger.warning(f"MQTT telemetry rejected: Unknown/inactive sensor '{sensor_code}' for device {device.id}.")
                return False

            # 4. Check license telemetry limits
            from app.database.redis import get_redis_client
            from app.modules.licensing.services.telemetry_limiter import check_telemetry_limits
            redis_client = get_redis_client()
            if not check_telemetry_limits(redis_client):
                logger.warning(f"Dropped MQTT telemetry from device {device.id}: License limit exceeded.")
                return False

            # 5. Build SERVER-TRUSTED payload (client cannot override device identity)
            trusted_payload = {
                "device": device.id,
                "sensor": sensor.code,
                "value": payload.get("value"),
                "timestamp": payload.get("timestamp"),
                "event_id": payload.get("event_id"),
            }

            # 6. Validate structural shape & data type
            validated = PayloadValidator.validate(trusted_payload)

            # 7. Store server-resolved gateway context in envelope
            envelope = {
                "payload": validated,
                "gateway_ctx": device.gateway_id,
                "source": "MQTT",
            }
            if validated.get("event_id"):
                envelope["event_id"] = validated["event_id"]

            QueueManager.enqueue(envelope)
            record_gateway_activity(
                device.gateway_id,
                "MQTT",
                device_id=device.id,
                event_type="telemetry",
                scope="device",
            )
            try:
                TelemetryIngestService._record_success_metrics(
                    device.id,
                    source="MQTT",
                    duplicate=False,
                    timestamp_iso=datetime.now(timezone.utc).isoformat(),
                )
                if (device.connectivity_protocol or "").upper() in {"MODBUS_TCP", "MODBUS_RTU", "OPC_UA"} or (
                    device.management_method or ""
                ).upper() == "GATEWAY_MANAGED":
                    TelemetryIngestService.record_southbound_status(
                        db,
                        device,
                        southbound_protocol=device.connectivity_protocol,
                        state="ONLINE",
                        read_ok=True,
                        advance_northbound=False,
                        uplink_protocol="MQTT",
                    )
            except Exception:
                pass
            logger.debug(f"Enqueued MQTT telemetry from device {device.id}, sensor {sensor.code}")
            return True

        except Exception as err:
            logger.exception(f"MQTT telemetry processing failed for device {device_id}: {err}")
            return False

        finally:
            db.close()

    @staticmethod
    def process_mqtt_heartbeat(*, device_id: str, message_type: str = "status", payload: dict | None = None) -> bool:
        """
        Record authenticated MQTT heartbeat / status activity for a device and its
        parent gateway in Redis and MySQL.
        """
        db = SessionLocal()
        try:
            device = db.get(Device, device_id)
            if not device or not device.is_active or device.status != "ACTIVE":
                logger.warning(f"MQTT {message_type} rejected: Device {device_id} not found or inactive.")
                return False

            gateway = db.get(Gateway, device.gateway_id)
            if not gateway or not gateway.is_active or gateway.status not in ("ACTIVE", "TRIAL"):
                logger.warning(f"MQTT {message_type} rejected: Gateway {device.gateway_id} inactive.")
                return False

            now_utc = datetime.now(timezone.utc)
            now_naive = now_utc.replace(tzinfo=None)

            # Support independent southbound health reporting on status topic
            if isinstance(payload, dict) and ("southbound_status" in payload or "read_ok" in payload):
                from app.modules.telemetry.services.telemetry_ingest_service import TelemetryIngestService
                sb_state = str(payload.get("southbound_status") or ("ONLINE" if payload.get("read_ok", True) else "ERROR")).upper()
                read_ok = bool(payload.get("read_ok", sb_state == "ONLINE"))
                TelemetryIngestService.record_southbound_status(
                    db,
                    device,
                    southbound_protocol=payload.get("southbound_protocol") or device.connectivity_protocol,
                    state=sb_state,
                    read_ok=read_ok,
                    host=payload.get("host"),
                    port=payload.get("port"),
                    unit_id=payload.get("unit_id"),
                    error=payload.get("error"),
                    latency_ms=payload.get("latency_ms"),
                    successful_reads=payload.get("successful_reads"),
                    failed_reads=payload.get("failed_reads"),
                    timestamp=now_utc,
                    advance_northbound=True,
                    uplink_protocol="MQTT",
                )
                return True

            device.last_seen = now_naive
            gateway.last_seen = now_naive
            db.commit()

            record_gateway_activity(
                gateway.id,
                "MQTT",
                device_id=device.id,
                event_type=message_type,
                scope="device",
                timestamp=now_utc,
            )
            return True
        except Exception as err:
            logger.exception(f"MQTT {message_type} processing failed for device {device_id}: {err}")
            return False
        finally:
            db.close()

    def start(self) -> None:
        """Start the listener in a background thread."""
        logger.info("Starting MQTT Listener thread...")
        self._stop_event.clear()

        # Connect to broker
        self.client.connect(
            host=settings.mqtt_host,
            port=settings.mqtt_effective_port,
            keepalive=60,
        )

        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def _run_loop(self):
        """Worker loop wrapper."""
        self.client.loop_forever()

    def stop(self) -> None:
        """Disconnect and stop client threads."""
        logger.info("Stopping MQTT Listener...")
        self.client.disconnect()
        self.client.loop_stop()
        if self._thread:
            self._thread.join(timeout=5.0)
        logger.info("MQTT Listener stopped.")
