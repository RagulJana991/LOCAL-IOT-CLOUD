"""phase5a3_2e_template_inheritance

Additive migration for Phase 5A.3.2-E:
  - Tracks template configuration application status, applied_at, applied_by,
    configuration_fingerprint, applied_summary_json, and idempotency_key on
    `device_template_assignments` so metadata-only assignments are strictly
    distinguished from instantiated configurations.
  - Tracks sensor provenance (`source`, `template_version_id`, `template_sensor_id`)
    on `sensors` so inherited sensors are distinguished from custom sensors.

Revision ID: 20261227_5a3_2e_inh
Revises: 20261226_5a3_2_tpl
Create Date: 2026-12-26 15:40:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "20261227_5a3_2e_inh"
down_revision: Union[str, Sequence[str], None] = "20261226_5a3_2_tpl"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _col_exists(inspector: sa.Inspector, table_name: str, column_name: str) -> bool:
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


def _idx_exists(inspector: sa.Inspector, table_name: str, index_name: str) -> bool:
    return any(idx["name"] == index_name for idx in inspector.get_indexes(table_name))


def _fk_exists(inspector: sa.Inspector, table_name: str, fk_name: str) -> bool:
    return any(fk["name"] == fk_name for fk in inspector.get_foreign_keys(table_name))


def _uq_exists(inspector: sa.Inspector, table_name: str, uq_name: str) -> bool:
    return any(uq["name"] == uq_name for uq in inspector.get_unique_constraints(table_name))


def _ck_exists(inspector: sa.Inspector, table_name: str, ck_name: str) -> bool:
    try:
        return any(cc["name"] == ck_name for cc in inspector.get_check_constraints(table_name))
    except NotImplementedError:
        return False


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. device_template_assignments — application tracking & idempotency
    if inspector.has_table("device_template_assignments"):
        tname = "device_template_assignments"
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table(tname, recreate="always") as batch_op:
                if not _col_exists(inspector, tname, "application_status"):
                    batch_op.add_column(
                        sa.Column(
                            "application_status",
                            sa.String(length=30),
                            server_default=sa.text("'ASSIGNED_ONLY'"),
                            nullable=False,
                        )
                    )
                if not _col_exists(inspector, tname, "applied_at"):
                    batch_op.add_column(
                        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True)
                    )
                if not _col_exists(inspector, tname, "applied_by"):
                    batch_op.add_column(
                        sa.Column("applied_by", mysql.CHAR(length=36), nullable=True)
                    )
                if not _col_exists(inspector, tname, "configuration_fingerprint"):
                    batch_op.add_column(
                        sa.Column("configuration_fingerprint", sa.String(length=64), nullable=True)
                    )
                if not _col_exists(inspector, tname, "applied_summary_json"):
                    batch_op.add_column(
                        sa.Column("applied_summary_json", sa.Text(), nullable=True)
                    )
                if not _col_exists(inspector, tname, "idempotency_key"):
                    batch_op.add_column(
                        sa.Column("idempotency_key", sa.String(length=128), nullable=True)
                    )
                if not _ck_exists(inspector, tname, "ck_template_assignments_application_status"):
                    batch_op.create_check_constraint(
                        "ck_template_assignments_application_status",
                        "application_status IN ('ASSIGNED_ONLY', 'APPLIED', 'PARTIAL', 'FAILED')",
                    )
                if not _uq_exists(inspector, tname, "uq_template_assignment_idempotency_key"):
                    batch_op.create_unique_constraint(
                        "uq_template_assignment_idempotency_key",
                        ["idempotency_key"],
                    )
                if not _fk_exists(inspector, tname, "fk_template_assignments_applied_by"):
                    batch_op.create_foreign_key(
                        "fk_template_assignments_applied_by",
                        "users",
                        ["applied_by"],
                        ["id"],
                        ondelete="SET NULL",
                    )
                if not _idx_exists(inspector, tname, "ix_template_assignments_application_status"):
                    batch_op.create_index(
                        "ix_template_assignments_application_status",
                        ["application_status"],
                        unique=False,
                    )
        else:
            if not _col_exists(inspector, tname, "application_status"):
                op.add_column(
                    tname,
                    sa.Column(
                        "application_status",
                        sa.String(length=30),
                        server_default=sa.text("'ASSIGNED_ONLY'"),
                        nullable=False,
                    ),
                )
            if not _col_exists(inspector, tname, "applied_at"):
                op.add_column(tname, sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True))
            if not _col_exists(inspector, tname, "applied_by"):
                op.add_column(tname, sa.Column("applied_by", mysql.CHAR(length=36), nullable=True))
            if not _col_exists(inspector, tname, "configuration_fingerprint"):
                op.add_column(tname, sa.Column("configuration_fingerprint", sa.String(length=64), nullable=True))
            if not _col_exists(inspector, tname, "applied_summary_json"):
                op.add_column(tname, sa.Column("applied_summary_json", sa.Text(), nullable=True))
            if not _col_exists(inspector, tname, "idempotency_key"):
                op.add_column(tname, sa.Column("idempotency_key", sa.String(length=128), nullable=True))
            if not _ck_exists(inspector, tname, "ck_template_assignments_application_status"):
                op.create_check_constraint(
                    "ck_template_assignments_application_status",
                    tname,
                    "application_status IN ('ASSIGNED_ONLY', 'APPLIED', 'PARTIAL', 'FAILED')",
                )
            if not _uq_exists(inspector, tname, "uq_template_assignment_idempotency_key"):
                op.create_unique_constraint(
                    "uq_template_assignment_idempotency_key",
                    tname,
                    ["idempotency_key"],
                )
            if not _fk_exists(inspector, tname, "fk_template_assignments_applied_by"):
                op.create_foreign_key(
                    "fk_template_assignments_applied_by",
                    tname,
                    "users",
                    ["applied_by"],
                    ["id"],
                    ondelete="SET NULL",
                )
            if not _idx_exists(inspector, tname, "ix_template_assignments_application_status"):
                op.create_index(
                    "ix_template_assignments_application_status",
                    tname,
                    ["application_status"],
                    unique=False,
                )

    # 2. sensors — template provenance
    inspector = sa.inspect(bind)
    if inspector.has_table("sensors"):
        tname = "sensors"
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table(tname, recreate="always") as batch_op:
                if not _col_exists(inspector, tname, "source"):
                    batch_op.add_column(
                        sa.Column(
                            "source",
                            sa.String(length=20),
                            server_default=sa.text("'MANUAL'"),
                            nullable=False,
                        )
                    )
                if not _col_exists(inspector, tname, "template_version_id"):
                    batch_op.add_column(
                        sa.Column("template_version_id", mysql.CHAR(length=36), nullable=True)
                    )
                if not _col_exists(inspector, tname, "template_sensor_id"):
                    batch_op.add_column(
                        sa.Column("template_sensor_id", mysql.CHAR(length=36), nullable=True)
                    )
                if not _ck_exists(inspector, tname, "ck_sensors_source"):
                    batch_op.create_check_constraint(
                        "ck_sensors_source",
                        "source IN ('MANUAL', 'TEMPLATE', 'ENROLLMENT')",
                    )
                if not _fk_exists(inspector, tname, "fk_sensors_template_version_id"):
                    batch_op.create_foreign_key(
                        "fk_sensors_template_version_id",
                        "device_template_versions",
                        ["template_version_id"],
                        ["id"],
                        ondelete="SET NULL",
                    )
                if not _fk_exists(inspector, tname, "fk_sensors_template_sensor_id"):
                    batch_op.create_foreign_key(
                        "fk_sensors_template_sensor_id",
                        "device_template_sensors",
                        ["template_sensor_id"],
                        ["id"],
                        ondelete="SET NULL",
                    )
                if not _idx_exists(inspector, tname, "ix_sensors_source"):
                    batch_op.create_index("ix_sensors_source", ["source"], unique=False)
                if not _idx_exists(inspector, tname, "ix_sensors_template_version_id"):
                    batch_op.create_index(
                        "ix_sensors_template_version_id", ["template_version_id"], unique=False
                    )
                if not _idx_exists(inspector, tname, "ix_sensors_template_sensor_id"):
                    batch_op.create_index(
                        "ix_sensors_template_sensor_id", ["template_sensor_id"], unique=False
                    )
        else:
            if not _col_exists(inspector, tname, "source"):
                op.add_column(
                    tname,
                    sa.Column(
                        "source",
                        sa.String(length=20),
                        server_default=sa.text("'MANUAL'"),
                        nullable=False,
                    ),
                )
            if not _col_exists(inspector, tname, "template_version_id"):
                op.add_column(tname, sa.Column("template_version_id", mysql.CHAR(length=36), nullable=True))
            if not _col_exists(inspector, tname, "template_sensor_id"):
                op.add_column(tname, sa.Column("template_sensor_id", mysql.CHAR(length=36), nullable=True))
            if not _ck_exists(inspector, tname, "ck_sensors_source"):
                op.create_check_constraint(
                    "ck_sensors_source",
                    tname,
                    "source IN ('MANUAL', 'TEMPLATE', 'ENROLLMENT')",
                )
            if not _fk_exists(inspector, tname, "fk_sensors_template_version_id"):
                op.create_foreign_key(
                    "fk_sensors_template_version_id",
                    tname,
                    "device_template_versions",
                    ["template_version_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
            if not _fk_exists(inspector, tname, "fk_sensors_template_sensor_id"):
                op.create_foreign_key(
                    "fk_sensors_template_sensor_id",
                    tname,
                    "device_template_sensors",
                    ["template_sensor_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
            if not _idx_exists(inspector, tname, "ix_sensors_source"):
                op.create_index("ix_sensors_source", tname, ["source"], unique=False)
            if not _idx_exists(inspector, tname, "ix_sensors_template_version_id"):
                op.create_index("ix_sensors_template_version_id", tname, ["template_version_id"], unique=False)
            if not _idx_exists(inspector, tname, "ix_sensors_template_sensor_id"):
                op.create_index("ix_sensors_template_sensor_id", tname, ["template_sensor_id"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("sensors"):
        tname = "sensors"
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table(tname, recreate="always") as batch_op:
                for fk in ("fk_sensors_template_sensor_id", "fk_sensors_template_version_id"):
                    if _fk_exists(inspector, tname, fk):
                        batch_op.drop_constraint(fk, type_="foreignkey")
                if _ck_exists(inspector, tname, "ck_sensors_source"):
                    batch_op.drop_constraint("ck_sensors_source", type_="check")
                for idx in ("ix_sensors_template_sensor_id", "ix_sensors_template_version_id", "ix_sensors_source"):
                    if _idx_exists(inspector, tname, idx):
                        batch_op.drop_index(idx)
                for col in ("template_sensor_id", "template_version_id", "source"):
                    if _col_exists(inspector, tname, col):
                        batch_op.drop_column(col)
        else:
            for fk in ("fk_sensors_template_sensor_id", "fk_sensors_template_version_id"):
                if _fk_exists(inspector, tname, fk):
                    op.drop_constraint(fk, tname, type_="foreignkey")
            if _ck_exists(inspector, tname, "ck_sensors_source"):
                op.drop_constraint("ck_sensors_source", tname, type_="check")
            for idx in ("ix_sensors_template_sensor_id", "ix_sensors_template_version_id", "ix_sensors_source"):
                if _idx_exists(inspector, tname, idx):
                    op.drop_index(idx, table_name=tname)
            for col in ("template_sensor_id", "template_version_id", "source"):
                if _col_exists(inspector, tname, col):
                    op.drop_column(tname, col)

    inspector = sa.inspect(bind)
    if inspector.has_table("device_template_assignments"):
        tname = "device_template_assignments"
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table(tname, recreate="always") as batch_op:
                if _fk_exists(inspector, tname, "fk_template_assignments_applied_by"):
                    batch_op.drop_constraint("fk_template_assignments_applied_by", type_="foreignkey")
                if _uq_exists(inspector, tname, "uq_template_assignment_idempotency_key"):
                    batch_op.drop_constraint("uq_template_assignment_idempotency_key", type_="unique")
                if _ck_exists(inspector, tname, "ck_template_assignments_application_status"):
                    batch_op.drop_constraint("ck_template_assignments_application_status", type_="check")
                if _idx_exists(inspector, tname, "ix_template_assignments_application_status"):
                    batch_op.drop_index("ix_template_assignments_application_status")
                for col in (
                    "idempotency_key",
                    "applied_summary_json",
                    "configuration_fingerprint",
                    "applied_by",
                    "applied_at",
                    "application_status",
                ):
                    if _col_exists(inspector, tname, col):
                        batch_op.drop_column(col)
        else:
            if _fk_exists(inspector, tname, "fk_template_assignments_applied_by"):
                op.drop_constraint("fk_template_assignments_applied_by", tname, type_="foreignkey")
            if _uq_exists(inspector, tname, "uq_template_assignment_idempotency_key"):
                op.drop_constraint("uq_template_assignment_idempotency_key", tname, type_="unique")
            if _ck_exists(inspector, tname, "ck_template_assignments_application_status"):
                op.drop_constraint("ck_template_assignments_application_status", tname, type_="check")
            if _idx_exists(inspector, tname, "ix_template_assignments_application_status"):
                op.drop_index("ix_template_assignments_application_status", table_name=tname)
            for col in (
                "idempotency_key",
                "applied_summary_json",
                "configuration_fingerprint",
                "applied_by",
                "applied_at",
                "application_status",
            ):
                if _col_exists(inspector, tname, col):
                    op.drop_column(tname, col)
