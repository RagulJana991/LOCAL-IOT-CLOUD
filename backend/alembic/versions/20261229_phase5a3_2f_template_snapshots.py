"""phase5a3_2f_template_snapshots

Additive migration for Phase 5A.3.2-F (Template Version Upgrades and Rollback):
  - Creates `device_template_snapshots` to store immutable, secret-free
    configuration snapshots captured before upgrades and controlled rollbacks.

Revision ID: 20261229_5a3_2f_upg
Revises: 20261227_5a3_2e_inh
Create Date: 2026-12-29 17:40:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "20261229_5a3_2f_upg"
down_revision: Union[str, Sequence[str], None] = "20261227_5a3_2e_inh"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _idx_exists(inspector: sa.Inspector, table_name: str, index_name: str) -> bool:
    return any(idx["name"] == index_name for idx in inspector.get_indexes(table_name))


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("device_template_snapshots"):
        op.create_table(
            "device_template_snapshots",
            sa.Column("id", mysql.CHAR(length=36), nullable=False),
            sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.Column("device_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("assignment_id", mysql.CHAR(length=36), nullable=True),
            sa.Column("template_version_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("target_template_version_id", mysql.CHAR(length=36), nullable=True),
            sa.Column(
                "snapshot_type",
                sa.String(length=20),
                server_default=sa.text("'PRE_UPGRADE'"),
                nullable=False,
            ),
            sa.Column("snapshot_reason", sa.String(length=255), nullable=True),
            sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
            sa.Column("snapshot_json", sa.Text(), nullable=False),
            sa.Column("created_by", mysql.CHAR(length=36), nullable=True),
            sa.Column("restored_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("restored_by", mysql.CHAR(length=36), nullable=True),
            sa.Column(
                "restored_count",
                sa.Integer(),
                server_default=sa.text("0"),
                nullable=False,
            ),
            sa.CheckConstraint(
                "snapshot_type IN ('PRE_UPGRADE', 'PRE_ROLLBACK', 'MANUAL')",
                name="ck_template_snapshots_type",
            ),
            sa.CheckConstraint(
                "restored_count >= 0",
                name="ck_template_snapshots_restored_count_nonneg",
            ),
            sa.ForeignKeyConstraint(
                ["device_id"],
                ["devices.id"],
                name="fk_template_snapshots_device_id",
                ondelete="RESTRICT",
            ),
            sa.ForeignKeyConstraint(
                ["assignment_id"],
                ["device_template_assignments.id"],
                name="fk_template_snapshots_assignment_id",
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["template_version_id"],
                ["device_template_versions.id"],
                name="fk_template_snapshots_template_version_id",
                ondelete="RESTRICT",
            ),
            sa.ForeignKeyConstraint(
                ["target_template_version_id"],
                ["device_template_versions.id"],
                name="fk_template_snapshots_target_version_id",
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["created_by"],
                ["users.id"],
                name="fk_template_snapshots_created_by",
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["restored_by"],
                ["users.id"],
                name="fk_template_snapshots_restored_by",
                ondelete="SET NULL",
            ),
            sa.PrimaryKeyConstraint("id"),
        )

    inspector = sa.inspect(bind)
    tname = "device_template_snapshots"
    for idx_name, cols in (
        ("ix_template_snapshots_device_id", ["device_id"]),
        ("ix_template_snapshots_assignment_id", ["assignment_id"]),
        ("ix_template_snapshots_template_version_id", ["template_version_id"]),
        ("ix_template_snapshots_target_template_version_id", ["target_template_version_id"]),
        ("ix_template_snapshots_created_by", ["created_by"]),
        ("ix_template_snapshots_restored_by", ["restored_by"]),
        ("ix_template_snapshots_device_created", ["device_id", "created_at"]),
        ("ix_template_snapshots_device_type", ["device_id", "snapshot_type"]),
    ):
        if not _idx_exists(inspector, tname, idx_name):
            op.create_index(idx_name, tname, cols, unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("device_template_snapshots"):
        op.drop_table("device_template_snapshots")
