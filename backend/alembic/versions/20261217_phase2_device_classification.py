"""phase2_device_classification_and_capabilities

Revision ID: 20261217_phase2_dev
Revises: 174031903c57
Create Date: 2026-12-17 11:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = "20261217_phase2_dev"
down_revision: Union[str, Sequence[str], None] = "174031903c57"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_exists(inspector: sa.Inspector, table_name: str, column_name: str) -> bool:
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


def _index_exists(inspector: sa.Inspector, table_name: str, index_name: str) -> bool:
    return any(idx["name"] == index_name for idx in inspector.get_indexes(table_name))


def upgrade() -> None:
    """Add device classification columns and device_protocol_configs / device_capabilities tables."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    device_cols = [
        ("device_category", sa.String(length=30), "UNCLASSIFIED", False),
        ("management_method", sa.String(length=30), "MANUAL", False),
        ("connectivity_protocol", sa.String(length=30), "MQTT", False),
        ("gateway_transport_protocol", sa.String(length=30), None, True),
        ("communication_mode", sa.String(length=20), "PUSH", False),
        ("virtual_config_json", sa.Text(), None, True),
    ]

    for col_name, col_type, default_val, nullable in device_cols:
        if not _column_exists(inspector, "devices", col_name):
            kwargs = {"nullable": nullable}
            if default_val is not None:
                kwargs["server_default"] = sa.text(f"'{default_val}'")
            op.add_column("devices", sa.Column(col_name, col_type, **kwargs))

    inspector = sa.inspect(bind)
    for idx_name, col_name in [
        ("ix_devices_device_category", "device_category"),
        ("ix_devices_management_method", "management_method"),
        ("ix_devices_connectivity_protocol", "connectivity_protocol"),
    ]:
        if not _index_exists(inspector, "devices", idx_name):
            op.create_index(idx_name, "devices", [col_name], unique=False)

    if not inspector.has_table("device_protocol_configs"):
        op.create_table(
            "device_protocol_configs",
            sa.Column("id", mysql.CHAR(length=36), nullable=False),
            sa.Column("device_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("protocol", sa.String(length=30), nullable=False),
            sa.Column("communication_mode", sa.String(length=20), server_default=sa.text("'PUSH'"), nullable=False),
            sa.Column("credential_ref", sa.String(length=255), nullable=True),
            sa.Column("config_json", sa.Text(), nullable=False),
            sa.Column("last_validated_at", sa.DateTime(), nullable=True),
            sa.Column("last_validation_status", sa.String(length=30), nullable=True),
            sa.Column("last_validation_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("device_id", name="uq_device_protocol_config_device_id"),
        )
        op.create_index("ix_device_protocol_configs_device_id", "device_protocol_configs", ["device_id"], unique=True)
        op.create_index("ix_device_protocol_configs_protocol", "device_protocol_configs", ["protocol"], unique=False)

    if not inspector.has_table("device_capabilities"):
        op.create_table(
            "device_capabilities",
            sa.Column("id", mysql.CHAR(length=36), nullable=False),
            sa.Column("device_id", mysql.CHAR(length=36), nullable=False),
            sa.Column("capability_key", sa.String(length=60), nullable=False),
            sa.Column("display_name", sa.String(length=120), nullable=False),
            sa.Column("category", sa.String(length=40), server_default=sa.text("'command'"), nullable=False),
            sa.Column("supported", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.Column("source", sa.String(length=40), server_default=sa.text("'manual'"), nullable=False),
            sa.Column("params_schema_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.text("1"), nullable=False),
            sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("device_id", "capability_key", name="uq_device_capability_key"),
        )
        op.create_index("ix_device_capabilities_device_id", "device_capabilities", ["device_id"], unique=False)
        op.create_index("ix_device_capabilities_capability_key", "device_capabilities", ["capability_key"], unique=False)


def downgrade() -> None:
    """Revert additive phase 2 device classification tables and columns."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("device_capabilities"):
        op.drop_table("device_capabilities")

    if inspector.has_table("device_protocol_configs"):
        op.drop_table("device_protocol_configs")

    inspector = sa.inspect(bind)
    for idx_name in [
        "ix_devices_connectivity_protocol",
        "ix_devices_management_method",
        "ix_devices_device_category",
    ]:
        if _index_exists(inspector, "devices", idx_name):
            op.drop_index(idx_name, table_name="devices")

    for col_name in [
        "virtual_config_json",
        "communication_mode",
        "gateway_transport_protocol",
        "connectivity_protocol",
        "management_method",
        "device_category",
    ]:
        if _column_exists(inspector, "devices", col_name):
            op.drop_column("devices", col_name)
