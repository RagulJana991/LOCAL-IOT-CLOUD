"""phase5a3_1_device_enrollment

Revision ID: 20261224_5a3_1_enr
Revises: 20261218_phase5_mb
Create Date: 2026-12-24 16:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "20261224_5a3_1_enr"
down_revision: Union[str, Sequence[str], None] = "20261218_phase5_mb"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_exists(inspector: sa.Inspector, table_name: str, column_name: str) -> bool:
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


def _index_exists(inspector: sa.Inspector, table_name: str, index_name: str) -> bool:
    return any(idx["name"] == index_name for idx in inspector.get_indexes(table_name))


def _unique_constraint_exists(inspector: sa.Inspector, table_name: str, constraint_name: str) -> bool:
    return any(uc["name"] == constraint_name for uc in inspector.get_unique_constraints(table_name))


def upgrade() -> None:
    """Add Phase 5A.3.1 device identity columns and enrollment tables."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. Extend devices with nullable external_device_id and enrollment_status
    if not _column_exists(inspector, "devices", "external_device_id"):
        op.add_column("devices", sa.Column("external_device_id", sa.String(length=100), nullable=True))
    if not _column_exists(inspector, "devices", "enrollment_status"):
        op.add_column("devices", sa.Column("enrollment_status", sa.String(length=30), nullable=True))

    inspector = sa.inspect(bind)
    if not _index_exists(inspector, "devices", "ix_devices_external_device_id"):
        op.create_index("ix_devices_external_device_id", "devices", ["external_device_id"], unique=False)
    if not _index_exists(inspector, "devices", "ix_devices_enrollment_status"):
        op.create_index("ix_devices_enrollment_status", "devices", ["enrollment_status"], unique=False)
    if not _unique_constraint_exists(inspector, "devices", "uq_device_gateway_external_id"):
        op.create_unique_constraint(
            "uq_device_gateway_external_id",
            "devices",
            ["gateway_id", "external_device_id"],
        )

    # 2. device_enrollment_tokens
    if not inspector.has_table("device_enrollment_tokens"):
        op.create_table(
            "device_enrollment_tokens",
            sa.Column("id", mysql.CHAR(length=36), nullable=False),
            sa.Column("token_id", sa.String(length=32), nullable=False),
            sa.Column("token_hash", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=150), server_default=sa.text("'Enrollment Token'"), nullable=False),
            sa.Column("project_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("gateway_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("template_id", mysql.CHAR(length=36), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("max_uses", sa.Integer(), server_default=sa.text("1"), nullable=False),
            sa.Column("used_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_by", mysql.CHAR(length=36), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["gateway_id"], ["gateways.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("token_id", name="uq_enrollment_tokens_token_id"),
            sa.UniqueConstraint("token_hash", name="uq_enrollment_tokens_token_hash"),
        )
        op.create_index("ix_device_enrollment_tokens_token_id", "device_enrollment_tokens", ["token_id"], unique=True)
        op.create_index("ix_device_enrollment_tokens_project_id", "device_enrollment_tokens", ["project_id"], unique=False)
        op.create_index("ix_device_enrollment_tokens_gateway_id", "device_enrollment_tokens", ["gateway_id"], unique=False)
        op.create_index("ix_device_enrollment_tokens_template_id", "device_enrollment_tokens", ["template_id"], unique=False)
        op.create_index("ix_device_enrollment_tokens_expires_at", "device_enrollment_tokens", ["expires_at"], unique=False)
        op.create_index("ix_device_enrollment_tokens_created_by", "device_enrollment_tokens", ["created_by"], unique=False)
        op.create_index("ix_enrollment_tokens_project_gateway", "device_enrollment_tokens", ["project_id", "gateway_id"], unique=False)
        op.create_index("ix_enrollment_tokens_active_expires", "device_enrollment_tokens", ["is_active", "expires_at"], unique=False)

    # 3. device_enrollments
    if not inspector.has_table("device_enrollments"):
        op.create_table(
            "device_enrollments",
            sa.Column("id", mysql.CHAR(length=36), nullable=False),
            sa.Column("enrollment_token_id", mysql.CHAR(length=36), nullable=True),
            sa.Column("project_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("gateway_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("device_id", mysql.CHAR(length=36), nullable=True),
            sa.Column("external_device_id", sa.String(length=100), nullable=False),
            sa.Column("device_name", sa.String(length=150), nullable=False),
            sa.Column("model", sa.String(length=100), nullable=True),
            sa.Column("firmware_version", sa.String(length=50), nullable=True),
            sa.Column("connectivity_protocol", sa.String(length=30), server_default=sa.text("'MQTT'"), nullable=False),
            sa.Column("capabilities_json", sa.Text(), nullable=True),
            sa.Column("template_id", mysql.CHAR(length=36), nullable=True),
            sa.Column("idempotency_key", sa.String(length=128), nullable=True),
            sa.Column("status", sa.String(length=30), server_default=sa.text("'PENDING'"), nullable=False),
            sa.Column("attempt_count", sa.Integer(), server_default=sa.text("1"), nullable=False),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("source_ip", sa.String(length=45), nullable=True),
            sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("enrolled_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.ForeignKeyConstraint(["enrollment_token_id"], ["device_enrollment_tokens.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["gateway_id"], ["gateways.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("gateway_id", "external_device_id", name="uq_enrollment_gateway_external_id"),
        )
        op.create_index("ix_device_enrollments_enrollment_token_id", "device_enrollments", ["enrollment_token_id"], unique=False)
        op.create_index("ix_device_enrollments_project_id", "device_enrollments", ["project_id"], unique=False)
        op.create_index("ix_device_enrollments_gateway_id", "device_enrollments", ["gateway_id"], unique=False)
        op.create_index("ix_device_enrollments_device_id", "device_enrollments", ["device_id"], unique=False)
        op.create_index("ix_device_enrollments_external_device_id", "device_enrollments", ["external_device_id"], unique=False)
        op.create_index("ix_device_enrollments_idempotency_key", "device_enrollments", ["idempotency_key"], unique=False)
        op.create_index("ix_device_enrollments_status", "device_enrollments", ["status"], unique=False)
        op.create_index("ix_enrollments_project_status", "device_enrollments", ["project_id", "status"], unique=False)
        op.create_index("ix_enrollments_gateway_idempotency", "device_enrollments", ["gateway_id", "idempotency_key"], unique=False)


def downgrade() -> None:
    """Revert Phase 5A.3.1 enrollment tables and device identity columns."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("device_enrollments"):
        op.drop_table("device_enrollments")

    if inspector.has_table("device_enrollment_tokens"):
        op.drop_table("device_enrollment_tokens")

    inspector = sa.inspect(bind)
    if _unique_constraint_exists(inspector, "devices", "uq_device_gateway_external_id"):
        op.drop_constraint("uq_device_gateway_external_id", "devices", type_="unique")
    if _index_exists(inspector, "devices", "ix_devices_enrollment_status"):
        op.drop_index("ix_devices_enrollment_status", table_name="devices")
    if _index_exists(inspector, "devices", "ix_devices_external_device_id"):
        op.drop_index("ix_devices_external_device_id", table_name="devices")
    if _column_exists(inspector, "devices", "enrollment_status"):
        op.drop_column("devices", "enrollment_status")
    if _column_exists(inspector, "devices", "external_device_id"):
        op.drop_column("devices", "external_device_id")
