"""add watch picks

Revision ID: 20261218000000
Revises: 20261212010000
Create Date: 2026-12-18 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20261218000000'
down_revision = '20261212010000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'watch_picks',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('symbol', sa.String(20), nullable=False),
        sa.Column('session_date', sa.Date(), nullable=False),
        sa.Column('rank', sa.Integer(), nullable=False),
        sa.Column('price', sa.Float(), nullable=False),
        sa.Column('currency', sa.String(3), nullable=True),
        sa.Column('exchange', sa.String(50), nullable=True),
        sa.Column('name', sa.String(255), nullable=True),
        sa.Column('rel_volume', sa.Float(), nullable=True),
        sa.Column('outcomes', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint('symbol', 'session_date', name='uq_watch_picks_symbol_session'),
    )
    op.create_index('ix_watch_picks_symbol', 'watch_picks', ['symbol'])
    op.create_index('ix_watch_picks_session_date', 'watch_picks', ['session_date'])


def downgrade() -> None:
    op.drop_index('ix_watch_picks_session_date', table_name='watch_picks')
    op.drop_index('ix_watch_picks_symbol', table_name='watch_picks')
    op.drop_table('watch_picks')
