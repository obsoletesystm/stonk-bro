"""add collection runs

Revision ID: 20261212010000
Revises: 20261212000000
Create Date: 2026-12-12 01:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20261212010000'
down_revision = '20261212000000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'collection_runs',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('ran_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('status', sa.String(10), nullable=False),
        sa.Column('new_items', sa.Integer(), nullable=False),
        sa.Column('feeds', sa.JSON(), nullable=False),
        sa.Column('error', sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('collection_runs')
