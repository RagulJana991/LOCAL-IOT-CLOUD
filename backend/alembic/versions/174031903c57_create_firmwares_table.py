"""create_firmwares_table

Revision ID: 174031903c57
Revises: 8f9a0b1c2d3e
Create Date: 2026-10-17 15:05:02.956322

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '174031903c57'
down_revision: Union[str, Sequence[str], None] = '8f9a0b1c2d3e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema - create firmwares table."""
    op.create_table(
        'firmwares',
        sa.Column('id', mysql.CHAR(length=36), nullable=False),
        sa.Column('organization_id', mysql.CHAR(length=36), nullable=False),
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('version', sa.String(length=50), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('changelog', sa.Text(), nullable=True),
        sa.Column('target_device_type', sa.String(length=50), nullable=False),
        sa.Column('target_hardware_version', sa.String(length=50), nullable=True),
        sa.Column('file_path', sa.String(length=500), nullable=False),
        sa.Column('original_filename', sa.String(length=255), nullable=False),
        sa.Column('file_size_bytes', sa.BigInteger(), nullable=False),
        sa.Column('checksum_sha256', sa.String(length=64), nullable=False),
        sa.Column('signature', sa.Text(), nullable=True),
        sa.Column('signature_algorithm', sa.String(length=50), nullable=True),
        sa.Column('status', sa.String(length=20), server_default='DRAFT', nullable=False),
        sa.Column('created_by', mysql.CHAR(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('organization_id', 'target_device_type', 'version', name='uq_firmware_org_device_version')
    )
    op.create_index('ix_firmware_target_lookup', 'firmwares', ['organization_id', 'target_device_type', 'status'], unique=False)
    op.create_index(op.f('ix_firmwares_checksum_sha256'), 'firmwares', ['checksum_sha256'], unique=False)
    op.create_index(op.f('ix_firmwares_created_by'), 'firmwares', ['created_by'], unique=False)
    op.create_index(op.f('ix_firmwares_name'), 'firmwares', ['name'], unique=False)
    op.create_index(op.f('ix_firmwares_organization_id'), 'firmwares', ['organization_id'], unique=False)
    op.create_index(op.f('ix_firmwares_status'), 'firmwares', ['status'], unique=False)
    op.create_index(op.f('ix_firmwares_target_device_type'), 'firmwares', ['target_device_type'], unique=False)
    op.create_index(op.f('ix_firmwares_target_hardware_version'), 'firmwares', ['target_hardware_version'], unique=False)
    op.create_index(op.f('ix_firmwares_version'), 'firmwares', ['version'], unique=False)


def downgrade() -> None:
    """Downgrade schema - drop firmwares table."""
    op.drop_index(op.f('ix_firmwares_version'), table_name='firmwares')
    op.drop_index(op.f('ix_firmwares_target_hardware_version'), table_name='firmwares')
    op.drop_index(op.f('ix_firmwares_target_device_type'), table_name='firmwares')
    op.drop_index(op.f('ix_firmwares_status'), table_name='firmwares')
    op.drop_index(op.f('ix_firmwares_organization_id'), table_name='firmwares')
    op.drop_index(op.f('ix_firmwares_name'), table_name='firmwares')
    op.drop_index(op.f('ix_firmwares_created_by'), table_name='firmwares')
    op.drop_index(op.f('ix_firmwares_checksum_sha256'), table_name='firmwares')
    op.drop_index('ix_firmware_target_lookup', table_name='firmwares')
    op.drop_table('firmwares')
