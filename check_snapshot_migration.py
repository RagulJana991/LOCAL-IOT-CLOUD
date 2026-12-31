"""PC1 disposable MySQL 8.4 migration rehearsal. Python 3.8+, Docker Linux containers.
Run with python check_snapshot_migration.py. No project credentials or host mounts.
The database starts empty. Only the temporary runner shares the DB's loopback.
"""
import re
import secrets
import subprocess
import sys
import time

BASE = "20261227_5a3_2e_inh"
TARGET = "20261229_5a3_2f_upg"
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

snap = "device_template_snapshots"
baseline = {}
required = set("id created_at updated_at is_active device_id template_version_id snapshot_type snapshot_hash snapshot_json restored_count".split())
optional = set("assignment_id target_template_version_id snapshot_reason created_by restored_at restored_by".split())
links = {
    "device_id": ("devices","RESTRICT"),
    "assignment_id": ("device_template_assignments","SET NULL"),
    "template_version_id": ("device_template_versions","RESTRICT"),
    "target_template_version_id": ("device_template_versions","SET NULL"),
    "created_by": ("users","SET NULL"), "restored_by": ("users","SET NULL")
}
indexes = {key:[key] for key in links}
indexes.update(device_created=["device_id","created_at"],device_type=["device_id","snapshot_type"])

def verify(rev):
    engine.dispose()
    ins = inspect(engine)
    names = set(ins.get_table_names())
    require(tables | {"sensors","devices","users"} <= names, "Missing Phase E tables")
    require((snap in names) == (rev == target), "Unexpected snapshot table state")
    require(names - {snap} == baseline.setdefault("tables",names - {snap}), "Legacy table set changed")
    for table in sorted(tables | {"sensors","devices"}):
        shape = [(x["name"],str(x["type"]),x["nullable"]) for x in ins.get_columns(table)]
        require(shape == baseline.setdefault(table,shape), "Legacy columns changed on " + table)
    with engine.connect() as c:
        require(c.execute(text("SELECT version_num FROM alembic_version")).scalars().all() == [rev],
                "Incorrect Alembic revision")
        if rev == base:
            print("Verified",rev,"without snapshots table")
            return
        cols = {x["name"]:x for x in ins.get_columns(snap)}
        require(set(cols) == required | optional, "Column mismatch: "+str(set(cols) ^ (required|optional)))
        require({k for k,v in cols.items() if v["nullable"]} == optional,"Incorrect nullability")
        require(ins.get_pk_constraint(snap)["constrained_columns"] == ["id"], "Unexpected primary key")
        actual = {k:(t,rule) for k,t,rule in c.execute(text("""
            SELECT k.COLUMN_NAME, k.REFERENCED_TABLE_NAME, r.DELETE_RULE
            FROM information_schema.KEY_COLUMN_USAGE k
            JOIN information_schema.REFERENTIAL_CONSTRAINTS r
              ON k.CONSTRAINT_SCHEMA=r.CONSTRAINT_SCHEMA AND k.CONSTRAINT_NAME=r.CONSTRAINT_NAME
              AND k.TABLE_NAME=r.TABLE_NAME
            WHERE k.TABLE_SCHEMA=DATABASE() AND k.TABLE_NAME=:name AND k.REFERENCED_COLUMN_NAME='id'
        """),{"name":snap})}
        require(actual == links, "Foreign key mismatch: "+str(actual))
        idx = {x["name"]:x["column_names"] for x in ins.get_indexes(snap) if not x["unique"]}
        for key,columns in indexes.items():
            require(idx.get("ix_template_snapshots_"+key) == columns,"Index mismatch: "+key)
        checks = set(c.execute(text("""
            SELECT CONSTRAINT_NAME FROM information_schema.TABLE_CONSTRAINTS
            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=:name
              AND CONSTRAINT_TYPE='CHECK' AND ENFORCED='YES'
        """),{"name":snap}).scalars())
        require({"ck_template_snapshots_type","ck_template_snapshots_restored_count_nonneg"} <= checks,
                "Missing enforced CHECK: "+str(checks))
        defaults = dict(c.execute(text("""
            SELECT COLUMN_NAME,COLUMN_DEFAULT FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=:name
        """),{"name":snap}).all())
        for key,value in {"snapshot_type":"PRE_UPGRADE","restored_count":"0","is_active":"1"}.items():
            require(str(defaults[key]) == value, "Unexpected default for "+key)
        require(c.execute(text("SELECT COUNT(*) FROM device_template_snapshots")).scalar_one()==0,
                "Expected empty snapshots table")
        print("Verified",rev,"16 columns, primary key, 6 FK rules, 8 indexes, 2 enforced checks and defaults")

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
