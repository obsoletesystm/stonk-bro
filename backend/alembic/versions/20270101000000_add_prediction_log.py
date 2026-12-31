"""add the log of predictions

Revision ID: 20270101000000
Revises: 20261231000000
Create Date: 2027-01-01 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20270101000000'
down_revision = '20261231000000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'prediction_log',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('symbol', sa.String(20), nullable=False),
        sa.Column('session_date', sa.Date(), nullable=False),
        sa.Column('predicted', sa.Float(), nullable=False),
        sa.Column('beats_baseline', sa.Boolean(), nullable=True),
        sa.Column('actual', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint('symbol', 'session_date', name='uq_prediction_log_symbol_session'),
    )
    op.create_index('ix_prediction_log_symbol', 'prediction_log', ['symbol'])
    op.create_index('ix_prediction_log_session_date', 'prediction_log', ['session_date'])


def downgrade() -> None:
    op.drop_table('prediction_log')
