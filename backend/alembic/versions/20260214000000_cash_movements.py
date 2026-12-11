"""cash_movements table

Revision ID: 20260214000000
Revises: 20260213000000
"""
from alembic import op
import sqlalchemy as sa

revision = '20260214000000'
down_revision = '20260213000000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'cash_movements',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('portfolio_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('occurred_on', sa.Date(), nullable=False),
        sa.Column('notes', sa.String(length=500), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.ForeignKeyConstraint(['portfolio_id'], ['portfolios.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.CheckConstraint("kind IN ('deposit', 'withdrawal')", name='ck_cash_movements_kind'),
        sa.CheckConstraint('amount > 0', name='ck_cash_movements_amount'),
    )
    op.create_index('ix_cash_movements_id', 'cash_movements', ['id'])
    op.create_index('ix_cash_movements_portfolio_id', 'cash_movements', ['portfolio_id'])


def downgrade() -> None:
    op.drop_index('ix_cash_movements_portfolio_id', table_name='cash_movements')
    op.drop_index('ix_cash_movements_id', table_name='cash_movements')
    op.drop_table('cash_movements')
