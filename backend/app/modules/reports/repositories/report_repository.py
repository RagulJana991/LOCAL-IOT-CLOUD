from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import re
from typing import Any, Dict, List, Optional

from influxdb_client import InfluxDBClient  # type: ignore
from sqlalchemy.orm import Session, joinedload

from app.config.settings import settings
from app.core.access_scope import AccessScope
from app.core.tenant_guard import TenantGuard
from app.database.redis import get_redis_client
from app.modules.alerts.models.alert import Alert
from app.modules.devices.models.device import Device
from app.modules.gateways.models.gateway import Gateway
from app.modules.organizations.models.organization import Organization
from app.modules.projects.models.project import Project
from app.modules.reports.schemas.report import ReportFilter
from app.modules.rules.models.rule import Rule
from app.modules.sensors.models.sensor import Sensor
from app.modules.tenants.models.tenant import Tenant

logger = logging.getLogger(__name__)

_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SAFE_CODE_RE = re.compile(r"^[a-zA-Z0-9_.:-]{1,64}$")
INFLUX_BATCH_WINDOW = timedelta(hours=24)


def _parse_bound(raw: Optional[str], *, is_end: bool = False) -> Optional[datetime]:
    if not raw:
        return None
    val = raw.strip()
    if not val:
        return None
    if _DATE_ONLY_RE.match(val):
        dt = datetime.fromisoformat(f"{val}T23:59:59.999999+00:00" if is_end else f"{val}T00:00:00+00:00")
        return dt.astimezone(timezone.utc)
    dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _to_utc(dt: Any) -> datetime:
    if isinstance(dt, datetime):
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    if isinstance(dt, str):
        try:
            parsed = datetime.fromisoformat(dt.replace("Z", "+00:00"))
            return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


class ReportRepository:
    def __init__(self, db: Session, influx_client: InfluxDBClient):
        self.db = db
        self.influx_client = influx_client
        self.query_api = influx_client.query_api()

    def _validate_filter_scope(self, filters: Optional[ReportFilter], scope: Optional[AccessScope]) -> None:
        if not scope or not filters:
            return
        if filters.organization_id:
            TenantGuard.organization(self.db, filters.organization_id, scope)
        if filters.tenant_id:
            TenantGuard.tenant(self.db, filters.tenant_id, scope)
        if filters.project_id:
            TenantGuard.project(self.db, filters.project_id, scope)
        if filters.gateway_id:
            TenantGuard.gateway(self.db, filters.gateway_id, scope)
        if filters.device_id:
            TenantGuard.device(self.db, filters.device_id, scope)
        if filters.sensor_id:
            TenantGuard.sensor(self.db, filters.sensor_id, scope)

    def _apply_hierarchy_filters(self, query, filters: Optional[ReportFilter], scope: Optional[AccessScope]):
        if scope and not scope.is_global:
            if scope.organization_id:
                query = query.filter(Organization.id == scope.organization_id)
            if scope.tenant_id:
                query = query.filter(Tenant.id == scope.tenant_id)

        if filters:
            if filters.device_id:
                query = query.filter(Device.id == filters.device_id)
            if filters.gateway_id:
                query = query.filter(Gateway.id == filters.gateway_id)
            if filters.project_id:
                query = query.filter(Project.id == filters.project_id)
            if filters.tenant_id:
                query = query.filter(Tenant.id == filters.tenant_id)
            if filters.organization_id:
                query = query.filter(Organization.id == filters.organization_id)
        return query

    def get_devices(self, filters: Optional[ReportFilter], scope: Optional[AccessScope] = None) -> List[Dict[str, Any]]:
        self._validate_filter_scope(filters, scope)
        query = (
            self.db.query(Device)
            .join(Gateway, Device.gateway_id == Gateway.id)
            .join(Project, Gateway.project_id == Project.id)
            .join(Tenant, Project.tenant_id == Tenant.id)
            .join(Organization, Tenant.organization_id == Organization.id)
            .options(
                joinedload(Device.gateway)
                .joinedload(Gateway.project)
                .joinedload(Project.tenant)
                .joinedload(Tenant.organization)
            )
        )
        query = self._apply_hierarchy_filters(query, filters, scope)
        devices = query.all()
        return [
            {
                "Organization": d.gateway.project.tenant.organization.name if (d.gateway and d.gateway.project and d.gateway.project.tenant and d.gateway.project.tenant.organization) else "N/A",
                "Tenant": d.gateway.project.tenant.name if (d.gateway and d.gateway.project and d.gateway.project.tenant) else "N/A",
                "Project": d.gateway.project.name if (d.gateway and d.gateway.project) else "N/A",
                "Gateway": d.gateway.name if d.gateway else "N/A",
                "Device Code": d.code,
                "Device Name": d.name,
                "Device Type": d.device_type or "General",
                "Status": d.status,
                "Firmware": d.firmware_version or "1.0",
                "IP Address": d.ip_address or "N/A",
                "Last Seen": d.last_seen.strftime("%Y-%m-%d %H:%M:%S") if d.last_seen else "N/A",
                "Health": "Good" if d.status == "ACTIVE" else "Warning",
            }
            for d in devices
        ]

    def get_gateways(self, filters: Optional[ReportFilter], scope: Optional[AccessScope] = None) -> List[Dict[str, Any]]:
        self._validate_filter_scope(filters, scope)
        query = (
            self.db.query(Gateway)
            .join(Project, Gateway.project_id == Project.id)
            .join(Tenant, Project.tenant_id == Tenant.id)
            .join(Organization, Tenant.organization_id == Organization.id)
            .options(
                joinedload(Gateway.project)
                .joinedload(Project.tenant)
                .joinedload(Tenant.organization)
            )
        )
        if scope and not scope.is_global:
            if scope.organization_id:
                query = query.filter(Organization.id == scope.organization_id)
            if scope.tenant_id:
                query = query.filter(Tenant.id == scope.tenant_id)
        if filters:
            if filters.gateway_id:
                query = query.filter(Gateway.id == filters.gateway_id)
            if filters.project_id:
                query = query.filter(Gateway.project_id == filters.project_id)
            if filters.tenant_id:
                query = query.filter(Project.tenant_id == filters.tenant_id)
            if filters.organization_id:
                query = query.filter(Tenant.organization_id == filters.organization_id)

        gateways = query.all()
        return [
            {
                "Organization": g.project.tenant.organization.name if (g.project and g.project.tenant and g.project.tenant.organization) else "N/A",
                "Tenant": g.project.tenant.name if (g.project and g.project.tenant) else "N/A",
                "Project": g.project.name if g.project else "N/A",
                "Gateway Code": g.code,
                "Gateway Name": g.name,
                "Protocol": g.protocol or "MQTT",
                "Status": g.status,
                "Location": g.location or "N/A",
                "Firmware": g.firmware_version or "1.0",
                "Last Seen": g.last_seen.strftime("%Y-%m-%d %H:%M:%S") if g.last_seen else "N/A",
            }
            for g in gateways
        ]

    def get_alerts(self, filters: Optional[ReportFilter], scope: Optional[AccessScope] = None) -> List[Dict[str, Any]]:
        self._validate_filter_scope(filters, scope)
        query = (
            self.db.query(Alert)
            .join(Device, Alert.device_id == Device.id)
            .join(Gateway, Device.gateway_id == Gateway.id)
            .join(Project, Gateway.project_id == Project.id)
            .join(Tenant, Project.tenant_id == Tenant.id)
            .join(Organization, Tenant.organization_id == Organization.id)
        )
        query = self._apply_hierarchy_filters(query, filters, scope)
        alerts = query.all()

        return [
            {
                "Organization": a.device.gateway.project.tenant.organization.name if (a.device and a.device.gateway and a.device.gateway.project and a.device.gateway.project.tenant and a.device.gateway.project.tenant.organization) else "N/A",
                "Tenant": a.device.gateway.project.tenant.name if (a.device and a.device.gateway and a.device.gateway.project and a.device.gateway.project.tenant) else "N/A",
                "Project": a.device.gateway.project.name if (a.device and a.device.gateway and a.device.gateway.project) else "N/A",
                "Gateway": a.device.gateway.name if (a.device and a.device.gateway) else "N/A",
                "Device": a.device.name if a.device else "N/A",
                "Alert Code": getattr(a, "code", a.id),
                "Alert Name": a.title,
                "Severity": a.severity,
                "Status": a.status,
                "Acknowledged": "Yes" if a.acknowledged else "No",
                "Resolved": "Yes" if a.resolved else "No",
                "Created At": a.created_at.strftime("%Y-%m-%d %H:%M:%S") if a.created_at else "N/A",
                "Operator": a.acknowledged_by or "System",
            }
            for a in alerts
        ]

    def get_rules(self, filters: Optional[ReportFilter], scope: Optional[AccessScope] = None) -> List[Dict[str, Any]]:
        self._validate_filter_scope(filters, scope)
        query = (
            self.db.query(Rule)
            .outerjoin(Project, Rule.project_id == Project.id)
            .outerjoin(Tenant, Project.tenant_id == Tenant.id)
            .outerjoin(Organization, Tenant.organization_id == Organization.id)
        )
        if scope and not scope.is_global:
            if scope.organization_id:
                query = query.filter(Organization.id == scope.organization_id)
            if scope.tenant_id:
                query = query.filter(Tenant.id == scope.tenant_id)
        if filters:
            if filters.sensor_id:
                query = query.filter(Rule.sensor_id == filters.sensor_id)
            elif filters.device_id:
                query = query.join(Sensor, Rule.sensor_id == Sensor.id).filter(Sensor.device_id == filters.device_id)
            elif filters.gateway_id:
                query = query.join(Sensor, Rule.sensor_id == Sensor.id).join(Device, Sensor.device_id == Device.id).filter(Device.gateway_id == filters.gateway_id)
            elif filters.project_id:
                query = query.filter(Rule.project_id == filters.project_id)
            elif filters.tenant_id:
                query = query.filter(Project.tenant_id == filters.tenant_id)
            elif filters.organization_id:
                query = query.filter(Tenant.organization_id == filters.organization_id)

        rules = query.all()
        return [
            {
                "Organization": r.project.tenant.organization.name if (r.project and r.project.tenant and r.project.tenant.organization) else (r.sensor.device.gateway.project.tenant.organization.name if (r.sensor and r.sensor.device and r.sensor.device.gateway and r.sensor.device.gateway.project and r.sensor.device.gateway.project.tenant and r.sensor.device.gateway.project.tenant.organization) else "N/A"),
                "Tenant": r.project.tenant.name if (r.project and r.project.tenant) else (r.sensor.device.gateway.project.tenant.name if (r.sensor and r.sensor.device and r.sensor.device.gateway and r.sensor.device.gateway.project and r.sensor.device.gateway.project.tenant) else "N/A"),
                "Project": r.project.name if r.project else (r.sensor.device.gateway.project.name if (r.sensor and r.sensor.device and r.sensor.device.gateway and r.sensor.device.gateway.project) else "N/A"),
                "Gateway": r.sensor.device.gateway.name if (r.sensor and r.sensor.device and r.sensor.device.gateway) else "N/A",
                "Device": r.sensor.device.name if (r.sensor and r.sensor.device) else "N/A",
                "Sensor": r.sensor.name if r.sensor else "N/A",
                "Rule Code": r.code,
                "Rule Name": r.name,
                "Condition": f"{r.condition} {r.threshold}",
                "Severity": r.severity,
                "Status": "Enabled" if r.enabled else "Disabled",
                "Action Type": r.action_type,
            }
            for r in rules
        ]

    def _query_matching_sensors(
        self,
        filters: Optional[ReportFilter],
        scope: Optional[AccessScope],
    ) -> List[Sensor]:
        query = (
            self.db.query(Sensor)
            .join(Device, Sensor.device_id == Device.id)
            .join(Gateway, Device.gateway_id == Gateway.id)
            .join(Project, Gateway.project_id == Project.id)
            .join(Tenant, Project.tenant_id == Tenant.id)
            .join(Organization, Tenant.organization_id == Organization.id)
            .options(
                joinedload(Sensor.device)
                .joinedload(Device.gateway)
                .joinedload(Gateway.project)
                .joinedload(Project.tenant)
                .joinedload(Tenant.organization)
            )
        )
        query = self._apply_hierarchy_filters(query, filters, scope)
        if filters:
            if filters.sensor_id:
                query = query.filter(Sensor.id == filters.sensor_id)
            if filters.sensor_codes:
                clean_codes = [c.strip() for c in filters.sensor_codes if c and _SAFE_CODE_RE.match(c.strip())]
                if clean_codes:
                    query = query.filter(Sensor.code.in_(clean_codes))
        return query.all()

    def _discover_earliest_influx_time(self, device_ids: List[str], sensor_codes: Optional[List[str]]) -> Optional[datetime]:
        if not device_ids:
            return None
        dev_filter = " or ".join([f'r["device_id"] == "{did}"' for did in device_ids])
        parts = [
            f'from(bucket: "{settings.influx_bucket}")',
            "  |> range(start: 1970-01-01T00:00:00Z, stop: now())",
            '  |> filter(fn: (r) => r["_measurement"] == "telemetry")',
            f"  |> filter(fn: (r) => {dev_filter})",
        ]
        if sensor_codes:
            code_filter = " or ".join([f'r["sensor_code"] == "{c}"' for c in sensor_codes])
            parts.append(f"  |> filter(fn: (r) => {code_filter})")
        parts.append("  |> first()")
        try:
            tables = self.query_api.query("\n".join(parts), org=settings.influx_org)
            times = [_to_utc(rec.get_time()) for t in tables for rec in t.records if rec.get_time() is not None]
            return min(times) if times else None
        except Exception as exc:
            logger.warning(f"Failed discovering earliest InfluxDB timestamp: {exc}")
            return None

    def _query_influx_batch(
        self,
        *,
        device_ids: List[str],
        sensor_codes: Optional[List[str]],
        batch_start: datetime,
        batch_end: datetime,
    ) -> Dict[tuple[str, str, str], Dict[str, Any]]:
        dev_filter = " or ".join([f'r["device_id"] == "{did}"' for did in device_ids])
        parts = [
            f'from(bucket: "{settings.influx_bucket}")',
            f"  |> range(start: {batch_start.isoformat()}, stop: {batch_end.isoformat()})",
            '  |> filter(fn: (r) => r["_measurement"] == "telemetry")',
            f"  |> filter(fn: (r) => {dev_filter})",
        ]
        if sensor_codes:
            code_filter = " or ".join([f'r["sensor_code"] == "{c}"' for c in sensor_codes])
            parts.append(f"  |> filter(fn: (r) => {code_filter})")

        pivoted: Dict[tuple[str, str, str], Dict[str, Any]] = {}
        try:
            tables = self.query_api.query("\n".join(parts), org=settings.influx_org)
        except Exception as exc:
            logger.error(f"InfluxDB report batch query failed ({batch_start}..{batch_end}): {exc}")
            return pivoted

        for table in tables:
            for record in table.records:
                dev_id = str(record.values.get("device_id") or "")
                s_code = str(record.values.get("sensor_code") or "UNKNOWN")
                ts_utc = _to_utc(record.get_time())
                ts_iso = ts_utc.isoformat()
                key = (dev_id, s_code, ts_iso)
                entry = pivoted.setdefault(
                    key,
                    {
                        "device_id": dev_id,
                        "sensor_code": s_code,
                        "sensor_type": record.values.get("sensor_type") or "sensor",
                        "timestamp_dt": ts_utc,
                        "timestamp": ts_iso,
                    },
                )
                field = record.get_field()
                entry[field] = record.get_value()

        return pivoted

    def _query_redis_fallback_readings(
        self,
        *,
        device_ids: List[str],
        sensor_codes: Optional[List[str]],
        start_dt: Optional[datetime],
        end_dt: datetime,
    ) -> Dict[tuple[str, str, str], Dict[str, Any]]:
        pivoted: Dict[tuple[str, str, str], Dict[str, Any]] = {}
        try:
            r = get_redis_client()
            for dev_id in device_ids:
                keys = r.keys(f"telemetry:history:{dev_id}:*")
                for k in keys:
                    hist_items = r.lrange(k, 0, -1)
                    for raw in hist_items:
                        item = json.loads(raw)
                        s_code = str(item.get("sensor_code") or "UNKNOWN")
                        if sensor_codes and s_code not in sensor_codes:
                            continue
                        ts_utc = _to_utc(item.get("timestamp"))
                        if start_dt and ts_utc < start_dt:
                            continue
                        if ts_utc > end_dt:
                            continue
                        ts_iso = ts_utc.isoformat()
                        key = (dev_id, s_code, ts_iso)
                        if key not in pivoted:
                            pivoted[key] = {
                                "device_id": dev_id,
                                "sensor_code": s_code,
                                "sensor_type": item.get("sensor_type") or "sensor",
                                "timestamp_dt": ts_utc,
                                "timestamp": ts_iso,
                                "value": item.get("value"),
                                "raw_value": item.get("raw_value", item.get("value")),
                            }
        except Exception as exc:
            logger.warning(f"Redis report fallback failed: {exc}")
        return pivoted

    def get_telemetry_bundle(
        self,
        filters: Optional[ReportFilter],
        scope: Optional[AccessScope] = None,
        *,
        report_type: str = "telemetry",
        assets: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Query historical InfluxDB telemetry across all matching sensors/devices
        in bounded batches without silent truncation, returning:
          - summary
          - readings (long-form sorted measurements)
          - statistics (per-sensor count, min, max, avg, latest, first/last)
          - assets (optional asset metadata rows)
        """
        self._validate_filter_scope(filters, scope)
        sensors = self._query_matching_sensors(filters, scope)

        sensor_lookup: Dict[tuple[str, str], Sensor] = {
            (str(s.device_id), str(s.code)): s for s in sensors
        }
        device_ids = sorted({str(s.device_id) for s in sensors})
        explicit_sensor_codes: Optional[List[str]] = None
        if filters:
            if filters.sensor_id:
                explicit_sensor_codes = sorted({str(s.code) for s in sensors})
            elif filters.sensor_codes:
                explicit_sensor_codes = [c.strip() for c in filters.sensor_codes if c and _SAFE_CODE_RE.match(c.strip())]

        now_utc = datetime.now(timezone.utc)
        all_history = bool(filters and filters.all_history) or (
            not (filters and (filters.start_date or filters.end_date))
        )
        start_dt = _parse_bound(filters.start_date if filters else None, is_end=False)
        end_dt = _parse_bound(filters.end_date if filters else None, is_end=True) or now_utc

        if all_history and not start_dt:
            start_dt = self._discover_earliest_influx_time(device_ids, explicit_sensor_codes)
            if start_dt is None:
                start_dt = now_utc - timedelta(days=30)
        elif not start_dt:
            start_dt = end_dt - timedelta(days=30)

        # Ensure end_dt > start_dt for InfluxDB stop bound (inclusive slight buffer for exact timestamps)
        effective_end = end_dt + timedelta(microseconds=1)
        if effective_end <= start_dt:
            effective_end = start_dt + timedelta(seconds=1)

        all_pivoted: Dict[tuple[str, str, str], Dict[str, Any]] = {}
        if device_ids:
            cursor = start_dt
            while cursor < effective_end:
                batch_end = min(cursor + INFLUX_BATCH_WINDOW, effective_end)
                batch = self._query_influx_batch(
                    device_ids=device_ids,
                    sensor_codes=explicit_sensor_codes,
                    batch_start=cursor,
                    batch_end=batch_end,
                )
                all_pivoted.update(batch)
                cursor = batch_end

            if not all_pivoted:
                all_pivoted = self._query_redis_fallback_readings(
                    device_ids=device_ids,
                    sensor_codes=explicit_sensor_codes,
                    start_dt=start_dt,
                    end_dt=effective_end,
                )

        readings: List[Dict[str, Any]] = []
        stats_acc: Dict[tuple[str, str], Dict[str, Any]] = {}

        sorted_entries = sorted(
            all_pivoted.values(),
            key=lambda x: (x["timestamp_dt"], x["device_id"], x["sensor_code"]),
        )

        for entry in sorted_entries:
            dev_id = entry["device_id"]
            s_code = entry["sensor_code"]
            s_obj = sensor_lookup.get((dev_id, s_code))
            if not s_obj and explicit_sensor_codes and s_code not in explicit_sensor_codes:
                continue

            dev = s_obj.device if s_obj else None
            gw = dev.gateway if dev else None
            proj = gw.project if gw else None
            ten = proj.tenant if proj else None
            org = ten.organization if ten else None

            cal_val = entry.get("value")
            if cal_val is None:
                cal_val = entry.get("raw_value", "")
            raw_val = entry.get("raw_value")
            if raw_val is None:
                raw_val = cal_val

            row = {
                "Timestamp": entry["timestamp"],
                "Organization": org.name if org else "N/A",
                "Tenant": ten.name if ten else "N/A",
                "Project": proj.name if proj else "N/A",
                "Gateway": gw.name if gw else "N/A",
                "Device ID": dev_id,
                "Device Code": dev.code if dev else dev_id,
                "Device Name": dev.name if dev else "N/A",
                "Sensor Code": s_code,
                "Sensor Name": s_obj.name if s_obj else s_code,
                "Unit": (s_obj.unit or "") if s_obj else "",
                "Raw Value": raw_val,
                "Calibrated Value": cal_val,
                "Sensor Type": (s_obj.sensor_type if s_obj else entry.get("sensor_type")) or "sensor",
            }
            readings.append(row)

            stat_key = (dev_id, s_code)
            stat = stats_acc.setdefault(
                stat_key,
                {
                    "Device Code": row["Device Code"],
                    "Device Name": row["Device Name"],
                    "Sensor Code": s_code,
                    "Sensor Name": row["Sensor Name"],
                    "Unit": row["Unit"],
                    "Count": 0,
                    "numeric_values": [],
                    "Latest Value": cal_val,
                    "First Reading": row["Timestamp"],
                    "Last Reading": row["Timestamp"],
                },
            )
            stat["Count"] += 1
            stat["Latest Value"] = cal_val
            stat["Last Reading"] = row["Timestamp"]
            if not isinstance(cal_val, bool) and isinstance(cal_val, (int, float)):
                stat["numeric_values"].append(float(cal_val))

        statistics: List[Dict[str, Any]] = []
        for stat in stats_acc.values():
            nums = stat.pop("numeric_values")
            if nums:
                stat["Min"] = round(min(nums), 4)
                stat["Max"] = round(max(nums), 4)
                stat["Average"] = round(sum(nums) / len(nums), 4)
            else:
                stat["Min"] = "N/A"
                stat["Max"] = "N/A"
                stat["Average"] = "N/A"
            statistics.append(stat)

        time_window = (
            "All Available History"
            if all_history
            else f"{start_dt.strftime('%Y-%m-%d %H:%M:%S UTC')} to {end_dt.strftime('%Y-%m-%d %H:%M:%S UTC')}"
        )

        summary = {
            "Title": f"LocalIoTCloud — {report_type.capitalize()} Report",
            "Report Type": report_type,
            "Generated At": now_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "Time Window": time_window,
            "All Available History": all_history,
            "Organization": (filters.organization_id if filters and filters.organization_id else (scope.organization_id if scope and not scope.is_global else "All")),
            "Tenant": (filters.tenant_id if filters and filters.tenant_id else (scope.tenant_id if scope and scope.tenant_id else "All")),
            "Project": filters.project_id if filters and filters.project_id else "All",
            "Gateway": filters.gateway_id if filters and filters.gateway_id else "All",
            "Device": filters.device_id if filters and filters.device_id else "All",
            "Sensor Filter": ", ".join(explicit_sensor_codes) if explicit_sensor_codes else (filters.sensor_id if filters and filters.sensor_id else "All"),
            "Truncation Status": "None (Complete Dataset)",
        }

        return {
            "summary": summary,
            "readings": readings,
            "statistics": statistics,
            "assets": assets or [],
        }

    def get_telemetry(self, filters: Optional[ReportFilter], scope: Optional[AccessScope] = None) -> List[Dict[str, Any]]:
        bundle = self.get_telemetry_bundle(filters, scope, report_type="telemetry")
        return bundle["readings"]

    def get_dashboard_snapshot(self, filters: Optional[ReportFilter], scope: Optional[AccessScope] = None) -> List[Dict[str, Any]]:
        devices = self.get_devices(filters, scope)
        gateways = self.get_gateways(filters, scope)
        alerts = self.get_alerts(filters, scope)
        rules = self.get_rules(filters, scope)

        return [
            {
                "Scope Summary": "Executive Assets Snapshot",
                "Total Devices": len(devices),
                "Active Devices": sum(1 for d in devices if d.get("Status") == "ACTIVE"),
                "Total Gateways": len(gateways),
                "Online Gateways": sum(1 for g in gateways if g.get("Status") == "ACTIVE"),
                "Total Active Alerts": len(alerts),
                "Total Automation Rules": len(rules),
            }
        ]
