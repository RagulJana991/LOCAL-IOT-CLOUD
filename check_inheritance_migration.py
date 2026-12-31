"""PC1 disposable MySQL 8.4 migration rehearsal. Python 3.8+, Docker Linux containers.
Run with python check_inheritance_migration.py. No project credentials or host mounts.
The database starts empty. Only the temporary runner shares the DB's loopback.
"""
import re
import secrets
import subprocess
import sys
import time

BASE = "20261226_5a3_2_tpl"
TARGET = "20261227_5a3_2e_inh"
BACKEND = "localiotcloud-backend:latest"
MYSQL = "mysql:8.4"

# Executed inside the local backend image with its installed application dependencies.
CHECK = r'''
import os
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from app.config.settings import settings
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

def require(condition, msg):
    if not condition:
        raise RuntimeError(msg)

url = make_url(settings.database_url)
require((url.host, url.port, url.username, url.database) ==
        ("127.0.0.1", 3306, "rehearsal", "tpl_rehearsal"), "Unexpected DB target. Stopping.")
engine = create_engine(url)
cfg = Config("alembic.ini")
base, target = os.environ["BASE_REV"], os.environ["TARGET_REV"]
history = ScriptDirectory.from_config(cfg)
require(history.get_heads() == [target], "Rebuild the backend and verify the migration head.")
require(history.get_revision(target).down_revision == base, "Unexpected migration parent.")
tables = {"device_templates", "device_template_versions", "device_template_sensors",
          "device_template_assignments"}
enrollment = ("device_enrollments", "device_enrollment_tokens")
with engine.connect() as c:
    version, schema = c.execute(text("SELECT VERSION(), DATABASE()")).one()
    require(version.startswith("8.4.") and schema == "tpl_rehearsal", "Expected test MySQL 8.4")
print("Connected to disposable MySQL", version)
require(not inspect(engine).get_table_names(), "Expected an empty schema.")

def verify(rev):
    engine.dispose()
    ins = inspect(engine)
    with engine.connect() as c:
        revisions = list(c.execute(text("SELECT version_num FROM alembic_version")).scalars())
    require(revisions == [rev], "Unexpected revision " + str(revisions))
    upgraded = rev == target
    present = tables.intersection(ins.get_table_names())
    require(present == tables, "Unexpected template tables " + str(present))
    for name in enrollment:
        cols = {col["name"]: col for col in ins.get_columns(name)}
        require("template_id" in cols, "Missing legacy template_id on " + name)
        require("template_version_id" in cols, "Version column mismatch " + name)
        if "template_version_id" in cols:
            require(cols["template_version_id"]["nullable"], "Version must be nullable")
            links = {(tuple(f["constrained_columns"]),f["referred_table"],tuple(f["referred_columns"]))
                     for f in ins.get_foreign_keys(name)}
            for expected in [(("template_id","project_id"),"device_templates",("id","project_id")),
                             (("template_version_id","template_id"),"device_template_versions",("id","template_id"))]:
                require(expected in links, "Missing composite FK on " + name + ": " + str(expected))
    table = "device_template_assignments"
    fields = {x["name"]: x for x in ins.get_columns(table)}
    require(fields.get("active_device_id",{}).get("computed",{}).get("persisted"),
            "Missing stored active_device_id")
    indexes = ins.get_indexes(table)
    def unique(name):
        return any(i["unique"] and i["column_names"] == [name] for i in indexes)
    require(unique("active_device_id"), "Missing unique active assignment index")
    additions = {table: {"application_status", "applied_at", "applied_by",
                         "configuration_fingerprint","applied_summary_json","idempotency_key"},
                 "sensors": {"source", "template_version_id", "template_sensor_id"}}
    for name, expected in additions.items():
        columns = {col["name"]: col for col in ins.get_columns(name)}
        found = set(columns) & expected
        require(found == (expected if upgraded else set()), "Phase E column mismatch on " +
                name + " observed " + str(sorted(found)))
        old = set(columns) - expected
        require(old == baseline.setdefault(name, old), "Legacy column names changed on " + name)
        if upgraded:
            field, default = ("source","MANUAL") if name == "sensors" else ("application_status","ASSIGNED_ONLY")
            with engine.connect() as c:
                value = c.execute(text("SELECT COLUMN_DEFAULT FROM information_schema.COLUMNS "
                                       "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME=:t AND COLUMN_NAME=:f"),
                                  {"t":name, "f":field}).scalar_one()
            require(value == default, "Unexpected default for " + field + " = " + repr(value))
            print("Verified", name, field, "default", value)
            for key in expected & {"idempotency_key", "template_version_id", "template_sensor_id"}:
                require(columns[key]["nullable"], "Expected nullable " + name + "." + key)
    require(unique("idempotency_key") == upgraded, "Unexpected idempotency key index state")
    print("Verified", rev, "with", len(present), "template tables")
    engine.dispose()

baseline = {}
for action, rev in [("upgrade",base), ("upgrade",target), ("downgrade",base), ("upgrade",target)]:
    print("Testing", action, rev)
    getattr(command, action)(cfg, rev)
    verify(rev)
'''

def docker(*args, timeout=90, data=None, check=True):
    p = subprocess.run(["docker", *args], input=data, capture_output=True, timeout=timeout)
    if check and p.returncode:
        raise RuntimeError((p.stderr or p.stdout).decode("utf-8", "replace")[-3000:])
    return p

def image_id(tag):
    result = docker("image","inspect","--format","{{.Id}}",tag)
    ident = result.stdout.decode().strip()
    if not re.fullmatch("sha256:[0-9a-f]{64}", ident):
        raise RuntimeError("Cannot verify local Docker image " + tag)
    return ident

def main():
    backend, mysql = image_id(BACKEND), image_id(MYSQL)
    password = secrets.token_hex(24)
    temp = "tpl-test-" + secrets.token_hex(8)
    ident = None
    try:
        print("Starting disposable MySQL. No host ports or live volumes.", flush=True)
        result = docker("run","-d","--network","none","--name",temp,
            "-e","MYSQL_DATABASE=tpl_rehearsal","-e","MYSQL_USER=rehearsal",
            "-e","MYSQL_PASSWORD="+password,"-e","MYSQL_ROOT_PASSWORD="+secrets.token_hex(24),mysql)
        ident = result.stdout.decode().strip()
        if not re.fullmatch("[0-9a-f]{64}", ident):
            ident = None
            raise RuntimeError("No temporary container ID")
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            p = docker("exec",ident,"sh","-c",
                'MYSQL_PWD="$MYSQL_PASSWORD" mysql --protocol=TCP -h127.0.0.1 -urehearsal -Nse "SELECT 1" tpl_rehearsal',
                check=False,timeout=12)
            if p.returncode == 0 and p.stdout.strip() == b"1":
                break
            time.sleep(2)
        else:
            raise RuntimeError("Temporary MySQL did not become ready within 150s.")
        env = dict(DB_HOST="127.0.0.1", DB_PORT="3306", DB_USER="rehearsal",
                   DB_PASSWORD=password, DB_NAME="tpl_rehearsal", APP_ENV="development",
                   SECRET_KEY=secrets.token_hex(32), JWT_SECRET_KEY=secrets.token_hex(32),
                   INFLUX_TOKEN=secrets.token_hex(24), BASE_REV=BASE,TARGET_REV=TARGET)
        flags = [arg for name, value in env.items() for arg in ("-e",name+"="+value)]
        print("Running isolated Alembic checks. This may take a minute.",flush=True)
        result = docker("run","--rm","-i","--network","container:"+ident,
                        "--no-healthcheck","-w","/app",*flags,backend,"python","-u","-",
                        data=CHECK.encode("utf-8"),check=False,timeout=360)
        output = result.stdout.decode("utf-8","replace")
        if result.returncode:
            output += "\n" + result.stderr.decode("utf-8","replace")[-3400:]
        for key in ["DB_PASSWORD","SECRET_KEY","JWT_SECRET_KEY","INFLUX_TOKEN"]:
            output = output.replace(env[key], "[hidden]")
        print(output.strip())
        if result.returncode:
            raise RuntimeError("Migration rehearsal failed. Keep live schema unchanged.")
    finally:
        if ident:
            docker("rm","-f","-v",ident)
            print("Removed temporary MySQL container and anonymous volumes.")
    print("PASS - isolated MySQL 8.4 migration round trip. No live migration performed.")

if __name__ == "__main__":
    try:
        main()
    except subprocess.TimeoutExpired:
        sys.exit("STOP - Docker command timed out. Inspect temporary tpl-test containers.")
    except (OSError, RuntimeError) as exc:
        sys.exit("STOP - " + str(exc))
