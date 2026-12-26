"""phase5a3_2_device_templates

Revision ID: 20261226_5a3_2_tpl
Revises: 20261224_5a3_1_enr
Create Date: 2026-12-26 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "20261226_5a3_2_tpl"
down_revision: Union[str, Sequence[str], None] = "20261224_5a3_1_enr"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_exists(inspector: sa.Inspector, table_name: str, column_name: str) -> bool:
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


def _index_exists(inspector: sa.Inspector, table_name: str, index_name: str) -> bool:
    return any(idx["name"] == index_name for idx in inspector.get_indexes(table_name))


def _fk_exists(inspector: sa.Inspector, table_name: str, fk_name: str) -> bool:
    return any(fk["name"] == fk_name for fk in inspector.get_foreign_keys(table_name))


def _check_exists(inspector: sa.Inspector, table_name: str, check_name: str) -> bool:
    try:
        return any(cc["name"] == check_name for cc in inspector.get_check_constraints(table_name))
    except NotImplementedError:
        return False


def _preflight_validate_enrollment_table(bind: sa.Connection, table_name: str) -> None:
    """
    Validate existing enrollment rows before applying composite template FKs.

    Never deletes or mutates incompatible rows. Raises RuntimeError with counts
    and sample IDs so operators can remediate explicitly before retrying.
    """
    inspector = sa.inspect(bind)
    if not inspector.has_table(table_name):
        return

    errors: list[str] = []

    if _column_exists(inspector, table_name, "template_id"):
        orphan_template_sql = sa.text(
            f"""
            SELECT e.id, e.project_id, e.template_id
            FROM {table_name} e
            LEFT JOIN device_templates t
              ON t.id = e.template_id AND t.project_id = e.project_id
            WHERE e.template_id IS NOT NULL
              AND t.id IS NULL
            """
        )
        rows = bind.execute(orphan_template_sql).fetchall()
        if rows:
            sample = ", ".join(
                f"(id={r[0]}, project_id={r[1]}, template_id={r[2]})" for r in rows[:10]
            )
            errors.append(
                f"{table_name}: {len(rows)} row(s) have orphaned or cross-project template_id "
                f"references. Samples: {sample}"
            )

    if _column_exists(inspector, table_name, "template_version_id"):
        orphan_version_sql = sa.text(
            f"""
            SELECT e.id, e.template_id, e.template_version_id
            FROM {table_name} e
            LEFT JOIN device_template_versions v
              ON v.id = e.template_version_id AND v.template_id = e.template_id
            WHERE e.template_version_id IS NOT NULL
              AND (e.template_id IS NULL OR v.id IS NULL)
            """
        )
        rows = bind.execute(orphan_version_sql).fetchall()
        if rows:
            sample = ", ".join(
                f"(id={r[0]}, template_id={r[1]}, template_version_id={r[2]})"
                for r in rows[:10]
            )
            errors.append(
                f"{table_name}: {len(rows)} row(s) have orphaned or mismatched template_version_id "
                f"references. Samples: {sample}"
            )

    if errors:
        raise RuntimeError(
            "Incompatible existing enrollment data detected; aborting migration without "
            "modifying records. " + " | ".join(errors)
        )


def _apply_enrollment_constraints(
    bind: sa.Connection,
    *,
    table_name: str,
    prefix: str,
    add_template_id_index: bool,
) -> None:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table_name):
        return

    fk_tpl = f"fk_{prefix}_template_project"
    fk_ver = f"fk_{prefix}_version_template"
    ck_ver = f"ck_{prefix}_version_requires_template"
    ix_tpl = f"ix_{table_name}_template_id"
    ix_ver = f"ix_{table_name}_template_version_id"
    ix_tpl_prj = f"ix_{prefix}_template_project"
    ix_ver_tpl = f"ix_{prefix}_template_version"

    if not _column_exists(inspector, table_name, "template_version_id"):
        op.add_column(
            table_name,
            sa.Column("template_version_id", mysql.CHAR(length=36), nullable=True),
        )

    _preflight_validate_enrollment_table(bind, table_name)

    inspector = sa.inspect(bind)
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table(table_name, recreate="always") as batch_op:
            if add_template_id_index and not _index_exists(inspector, table_name, ix_tpl):
                batch_op.create_index(ix_tpl, ["template_id"], unique=False)
            if not _index_exists(inspector, table_name, ix_ver):
                batch_op.create_index(ix_ver, ["template_version_id"], unique=False)
            if not _index_exists(inspector, table_name, ix_tpl_prj):
                batch_op.create_index(ix_tpl_prj, ["template_id", "project_id"], unique=False)
            if not _index_exists(inspector, table_name, ix_ver_tpl):
                batch_op.create_index(ix_ver_tpl, ["template_version_id", "template_id"], unique=False)
            if not _fk_exists(inspector, table_name, fk_tpl):
                batch_op.create_foreign_key(
                    fk_tpl,
                    "device_templates",
                    ["template_id", "project_id"],
                    ["id", "project_id"],
                    ondelete="RESTRICT",
                )
            if not _fk_exists(inspector, table_name, fk_ver):
                batch_op.create_foreign_key(
                    fk_ver,
                    "device_template_versions",
                    ["template_version_id", "template_id"],
                    ["id", "template_id"],
                    ondelete="RESTRICT",
                )
            if not _check_exists(inspector, table_name, ck_ver):
                batch_op.create_check_constraint(
                    ck_ver,
                    "template_version_id IS NULL OR template_id IS NOT NULL",
                )
    else:
        if add_template_id_index and not _index_exists(inspector, table_name, ix_tpl):
            op.create_index(ix_tpl, table_name, ["template_id"], unique=False)
        if not _index_exists(inspector, table_name, ix_ver):
            op.create_index(ix_ver, table_name, ["template_version_id"], unique=False)
        if not _index_exists(inspector, table_name, ix_tpl_prj):
            op.create_index(ix_tpl_prj, table_name, ["template_id", "project_id"], unique=False)
        if not _index_exists(inspector, table_name, ix_ver_tpl):
            op.create_index(ix_ver_tpl, table_name, ["template_version_id", "template_id"], unique=False)
        if not _fk_exists(inspector, table_name, fk_tpl):
            op.create_foreign_key(
                fk_tpl,
                table_name,
                "device_templates",
                ["template_id", "project_id"],
                ["id", "project_id"],
                ondelete="RESTRICT",
            )
        if not _fk_exists(inspector, table_name, fk_ver):
            op.create_foreign_key(
                fk_ver,
                table_name,
                "device_template_versions",
                ["template_version_id", "template_id"],
                ["id", "template_id"],
                ondelete="RESTRICT",
            )
        if not _check_exists(inspector, table_name, ck_ver):
            op.create_check_constraint(
                ck_ver,
                table_name,
                "template_version_id IS NULL OR template_id IS NOT NULL",
            )


def _revert_enrollment_constraints(
    bind: sa.Connection,
    *,
    table_name: str,
    prefix: str,
    drop_template_id_index: bool,
) -> None:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table_name):
        return

    fk_tpl = f"fk_{prefix}_template_project"
    fk_ver = f"fk_{prefix}_version_template"
    ck_ver = f"ck_{prefix}_version_requires_template"
    ix_tpl = f"ix_{table_name}_template_id"
    ix_ver = f"ix_{table_name}_template_version_id"
    ix_tpl_prj = f"ix_{prefix}_template_project"
    ix_ver_tpl = f"ix_{prefix}_template_version"

    if bind.dialect.name == "sqlite":
        with op.batch_alter_table(table_name, recreate="always") as batch_op:
            if _fk_exists(inspector, table_name, fk_ver):
                batch_op.drop_constraint(fk_ver, type_="foreignkey")
            if _fk_exists(inspector, table_name, fk_tpl):
                batch_op.drop_constraint(fk_tpl, type_="foreignkey")
            if _check_exists(inspector, table_name, ck_ver):
                batch_op.drop_constraint(ck_ver, type_="check")
            if _index_exists(inspector, table_name, ix_ver_tpl):
                batch_op.drop_index(ix_ver_tpl)
            if _index_exists(inspector, table_name, ix_tpl_prj):
                batch_op.drop_index(ix_tpl_prj)
            if _index_exists(inspector, table_name, ix_ver):
                batch_op.drop_index(ix_ver)
            if drop_template_id_index and _index_exists(inspector, table_name, ix_tpl):
                batch_op.drop_index(ix_tpl)
            if _column_exists(inspector, table_name, "template_version_id"):
                batch_op.drop_column("template_version_id")
    else:
        if _fk_exists(inspector, table_name, fk_ver):
            op.drop_constraint(fk_ver, table_name, type_="foreignkey")
        if _fk_exists(inspector, table_name, fk_tpl):
            op.drop_constraint(fk_tpl, table_name, type_="foreignkey")
        if _check_exists(inspector, table_name, ck_ver):
            op.drop_constraint(ck_ver, table_name, type_="check")
        if _index_exists(inspector, table_name, ix_ver_tpl):
            op.drop_index(ix_ver_tpl, table_name=table_name)
        if _index_exists(inspector, table_name, ix_tpl_prj):
            op.drop_index(ix_tpl_prj, table_name=table_name)
        if _index_exists(inspector, table_name, ix_ver):
            op.drop_index(ix_ver, table_name=table_name)
        if drop_template_id_index and _index_exists(inspector, table_name, ix_tpl):
            op.drop_index(ix_tpl, table_name=table_name)
        if _column_exists(inspector, table_name, "template_version_id"):
            op.drop_column(table_name, "template_version_id")


def upgrade() -> None:
    """Create Phase 5A.3.2-B reusable device template tables and enrollment FKs."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. device_templates
    if not inspector.has_table("device_templates"):
        op.create_table(
            "device_templates",
            sa.Column("id", mysql.CHAR(length=36), nullable=False),
            sa.Column("project_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("code", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=150), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column(
                "device_category",
                sa.String(length=30),
                server_default=sa.text("'UNCLASSIFIED'"),
                nullable=False,
            ),
            sa.Column("manufacturer", sa.String(length=100), nullable=True),
            sa.Column("model", sa.String(length=100), nullable=True),
            sa.Column(
                "status",
                sa.String(length=20),
                server_default=sa.text("'ACTIVE'"),
                nullable=False,
            ),
            sa.Column("created_by", mysql.CHAR(length=36), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.ForeignKeyConstraint(
                ["project_id"],
                ["projects.id"],
                name="fk_device_templates_project_id",
                ondelete="RESTRICT",
            ),
            sa.ForeignKeyConstraint(
                ["created_by"],
                ["users.id"],
                name="fk_device_templates_created_by",
                ondelete="SET NULL",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_device_templates"),
            sa.UniqueConstraint("project_id", "code", name="uq_device_template_project_code"),
            sa.UniqueConstraint("id", "project_id", name="uq_device_template_id_project"),
            sa.CheckConstraint(
                "status IN ('ACTIVE', 'INACTIVE', 'DEPRECATED', 'ARCHIVED')",
                name="ck_device_templates_status",
            ),
            sa.CheckConstraint(
                "device_category IN ('EMBEDDED', 'INDUSTRIAL', 'LINUX', 'UNCLASSIFIED', 'VIRTUAL')",
                name="ck_device_templates_category",
            ),
        )
        op.create_index("ix_device_templates_project_id", "device_templates", ["project_id"], unique=False)
        op.create_index("ix_device_templates_name", "device_templates", ["name"], unique=False)
        op.create_index("ix_device_templates_device_category", "device_templates", ["device_category"], unique=False)
        op.create_index("ix_device_templates_status", "device_templates", ["status"], unique=False)
        op.create_index("ix_device_templates_created_by", "device_templates", ["created_by"], unique=False)
        op.create_index("ix_device_templates_project_status", "device_templates", ["project_id", "status"], unique=False)

    # 2. device_template_versions
    inspector = sa.inspect(bind)
    if not inspector.has_table("device_template_versions"):
        op.create_table(
            "device_template_versions",
            sa.Column("id", mysql.CHAR(length=36), nullable=False),
            sa.Column("template_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("version_number", sa.Integer(), nullable=False),
            sa.Column("version_label", sa.String(length=50), nullable=False),
            sa.Column("connectivity_protocol", sa.String(length=30), nullable=False),
            sa.Column("gateway_transport_protocol", sa.String(length=30), nullable=True),
            sa.Column(
                "management_method",
                sa.String(length=30),
                server_default=sa.text("'MANUAL'"),
                nullable=False,
            ),
            sa.Column("protocol_config_json", sa.Text(), nullable=True),
            sa.Column("capabilities_json", sa.Text(), nullable=True),
            sa.Column("metadata_schema_json", sa.Text(), nullable=True),
            sa.Column(
                "status",
                sa.String(length=20),
                server_default=sa.text("'DRAFT'"),
                nullable=False,
            ),
            sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("published_by", mysql.CHAR(length=36), nullable=True),
            sa.Column("change_notes", sa.Text(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.ForeignKeyConstraint(
                ["template_id"],
                ["device_templates.id"],
                name="fk_template_versions_template_id",
                ondelete="RESTRICT",
            ),
            sa.ForeignKeyConstraint(
                ["published_by"],
                ["users.id"],
                name="fk_template_versions_published_by",
                ondelete="SET NULL",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_device_template_versions"),
            sa.UniqueConstraint(
                "template_id",
                "version_number",
                name="uq_template_version_template_number",
            ),
            sa.UniqueConstraint(
                "template_id",
                "version_label",
                name="uq_template_version_template_label",
            ),
            sa.UniqueConstraint(
                "id",
                "template_id",
                name="uq_template_version_id_template",
            ),
            sa.CheckConstraint(
                "version_number >= 1",
                name="ck_template_versions_number_positive",
            ),
            sa.CheckConstraint(
                "status IN ('DRAFT', 'PUBLISHED', 'DEPRECATED')",
                name="ck_template_versions_status",
            ),
            sa.CheckConstraint(
                "connectivity_protocol IN ('COAP', 'HTTP', 'MODBUS_RTU', 'MODBUS_TCP', 'MQTT', 'OPC_UA', 'WEBSOCKET')",
                name="ck_template_versions_connectivity_protocol",
            ),
            sa.CheckConstraint(
                "gateway_transport_protocol IS NULL OR gateway_transport_protocol IN ('COAP', 'HTTP', 'MQTT', 'WEBSOCKET')",
                name="ck_template_versions_gateway_transport",
            ),
            sa.CheckConstraint(
                "management_method IN ('EXTERNALLY_MANAGED', 'GATEWAY_MANAGED', 'MANUAL', 'SSH_MANAGED', 'VES_MANAGED')",
                name="ck_template_versions_management_method",
            ),
        )
        op.create_index("ix_device_template_versions_template_id", "device_template_versions", ["template_id"], unique=False)
        op.create_index("ix_device_template_versions_connectivity_protocol", "device_template_versions", ["connectivity_protocol"], unique=False)
        op.create_index("ix_device_template_versions_status", "device_template_versions", ["status"], unique=False)
        op.create_index("ix_device_template_versions_published_by", "device_template_versions", ["published_by"], unique=False)
        op.create_index("ix_template_versions_template_status", "device_template_versions", ["template_id", "status"], unique=False)

    # 3. device_template_sensors
    inspector = sa.inspect(bind)
    if not inspector.has_table("device_template_sensors"):
        op.create_table(
            "device_template_sensors",
            sa.Column("id", mysql.CHAR(length=36), nullable=False),
            sa.Column("template_version_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("code", sa.String(length=20), nullable=False),
            sa.Column("name", sa.String(length=150), nullable=False),
            sa.Column(
                "sensor_type",
                sa.String(length=50),
                server_default=sa.text("'CUSTOM'"),
                nullable=False,
            ),
            sa.Column("unit", sa.String(length=20), nullable=True),
            sa.Column(
                "data_type",
                sa.String(length=20),
                server_default=sa.text("'number'"),
                nullable=False,
            ),
            sa.Column("min_value", sa.Float(), nullable=True),
            sa.Column("max_value", sa.Float(), nullable=True),
            sa.Column("default_value", sa.String(length=255), nullable=True),
            sa.Column("sampling_interval", sa.Integer(), server_default=sa.text("5"), nullable=True),
            sa.Column("calibration_scale", sa.Float(), server_default=sa.text("1.0"), nullable=False),
            sa.Column("calibration_offset", sa.Float(), server_default=sa.text("0.0"), nullable=False),
            sa.Column("register_mapping_json", sa.Text(), nullable=True),
            sa.Column("is_required", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.ForeignKeyConstraint(
                ["template_version_id"],
                ["device_template_versions.id"],
                name="fk_template_sensors_version_id",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_device_template_sensors"),
            sa.UniqueConstraint(
                "template_version_id",
                "code",
                name="uq_template_sensor_version_code",
            ),
            sa.CheckConstraint(
                "min_value IS NULL OR max_value IS NULL OR min_value <= max_value",
                name="ck_template_sensors_min_max",
            ),
            sa.CheckConstraint(
                "sampling_interval IS NULL OR sampling_interval >= 1",
                name="ck_template_sensors_sampling_interval_positive",
            ),
            sa.CheckConstraint(
                "calibration_scale != 0",
                name="ck_template_sensors_calibration_scale_nonzero",
            ),
            sa.CheckConstraint(
                "display_order >= 0",
                name="ck_template_sensors_display_order_nonneg",
            ),
            sa.CheckConstraint(
                "data_type IN ('number', 'boolean', 'string', 'json', 'geo')",
                name="ck_template_sensors_data_type",
            ),
        )
        op.create_index("ix_device_template_sensors_template_version_id", "device_template_sensors", ["template_version_id"], unique=False)
        op.create_index("ix_device_template_sensors_name", "device_template_sensors", ["name"], unique=False)
        op.create_index("ix_template_sensors_version_order", "device_template_sensors", ["template_version_id", "display_order"], unique=False)

    # 4. device_template_assignments
    inspector = sa.inspect(bind)
    if not inspector.has_table("device_template_assignments"):
        op.create_table(
            "device_template_assignments",
            sa.Column("id", mysql.CHAR(length=36), nullable=False),
            sa.Column("device_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("template_version_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("assigned_by", mysql.CHAR(length=36), nullable=True),
            sa.Column(
                "assigned_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column(
                "assignment_source",
                sa.String(length=20),
                server_default=sa.text("'MANUAL'"),
                nullable=False,
            ),
            sa.Column(
                "status",
                sa.String(length=20),
                server_default=sa.text("'ACTIVE'"),
                nullable=False,
            ),
            sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column(
                "active_device_id",
                mysql.CHAR(length=36),
                sa.Computed(
                    "CASE WHEN status = 'ACTIVE' THEN device_id ELSE NULL END",
                    persisted=True,
                ),
                nullable=True,
            ),
            sa.Column(
                "created_at",
                sa.DateTime(),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=False,
            ),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.ForeignKeyConstraint(
                ["device_id"],
                ["devices.id"],
                name="fk_template_assignments_device_id",
                ondelete="RESTRICT",
            ),
            sa.ForeignKeyConstraint(
                ["template_version_id"],
                ["device_template_versions.id"],
                name="fk_template_assignments_version_id",
                ondelete="RESTRICT",
            ),
            sa.ForeignKeyConstraint(
                ["assigned_by"],
                ["users.id"],
                name="fk_template_assignments_assigned_by",
                ondelete="SET NULL",
            ),
            sa.PrimaryKeyConstraint("id", name="pk_device_template_assignments"),
            sa.UniqueConstraint(
                "active_device_id",
                name="uq_template_assignment_active_device",
            ),
            sa.CheckConstraint(
                "assignment_source IN ('MANUAL', 'ENROLLMENT', 'UPGRADE', 'ROLLBACK')",
                name="ck_template_assignments_source",
            ),
            sa.CheckConstraint(
                "status IN ('ACTIVE', 'SUPERSEDED', 'REMOVED')",
                name="ck_template_assignments_status",
            ),
            sa.CheckConstraint(
                "status != 'ACTIVE' OR ended_at IS NULL",
                name="ck_template_assignments_active_not_ended",
            ),
        )
        op.create_index("ix_device_template_assignments_device_id", "device_template_assignments", ["device_id"], unique=False)
        op.create_index("ix_device_template_assignments_template_version_id", "device_template_assignments", ["template_version_id"], unique=False)
        op.create_index("ix_device_template_assignments_assigned_by", "device_template_assignments", ["assigned_by"], unique=False)
        op.create_index("ix_device_template_assignments_status", "device_template_assignments", ["status"], unique=False)
        op.create_index("ix_template_assignments_device_status", "device_template_assignments", ["device_id", "status"], unique=False)
        op.create_index("ix_template_assignments_version_status", "device_template_assignments", ["template_version_id", "status"], unique=False)

    # 5. Wire nullable template/version FKs onto enrollment tables after preflight validation
    _apply_enrollment_constraints(
        bind,
        table_name="device_enrollment_tokens",
        prefix="enrollment_tokens",
        add_template_id_index=False,
    )
    _apply_enrollment_constraints(
        bind,
        table_name="device_enrollments",
        prefix="enrollments",
        add_template_id_index=True,
    )


def downgrade() -> None:
    """Revert Phase 5A.3.2-B device template tables and enrollment template FKs."""
    bind = op.get_bind()

    _revert_enrollment_constraints(
        bind,
        table_name="device_enrollments",
        prefix="enrollments",
        drop_template_id_index=True,
    )
    _revert_enrollment_constraints(
        bind,
        table_name="device_enrollment_tokens",
        prefix="enrollment_tokens",
        drop_template_id_index=False,
    )

    inspector = sa.inspect(bind)
    for table_name in (
        "device_template_assignments",
        "device_template_sensors",
        "device_template_versions",
        "device_templates",
    ):
        if inspector.has_table(table_name):
            op.drop_table(table_name)
