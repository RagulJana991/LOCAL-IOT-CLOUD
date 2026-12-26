"""phase5_sensor_register_mapping

Revision ID: 20261218_phase5_mb
Revises: 20261217_phase2_dev
Create Date: 2026-12-18 11:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "20261218_phase5_mb"
down_revision: Union[str, Sequence[str], None] = "20261217_phase2_dev"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_exists(inspector: sa.Inspector, table_name: str, column_name: str) -> bool:
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


def upgrade() -> None:
    """Add nullable register_mapping_json column to sensors for industrial protocol mapping."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not _column_exists(inspector, "sensors", "register_mapping_json"):
        op.add_column("sensors", sa.Column("register_mapping_json", sa.Text(), nullable=True))


def downgrade() -> None:
    """Remove register_mapping_json column from sensors."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if _column_exists(inspector, "sensors", "register_mapping_json"):
        op.drop_column("sensors", "register_mapping_json")
