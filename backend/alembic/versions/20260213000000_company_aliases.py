"""company_aliases table

Revision ID: 20260213000000
Revises: 20260212000000
"""
from alembic import op
import sqlalchemy as sa

revision = '20260213000000'
down_revision = '20260212000000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'company_aliases',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('alias', sa.String(255), nullable=False, unique=True),
        sa.Column('symbol', sa.String(12), nullable=False),
        sa.Column('status', sa.String(10), nullable=False, server_default='pending'),
        sa.Column('source', sa.String(10), nullable=False, server_default='llm'),
        sa.Column('seen_count', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_company_aliases_status', 'company_aliases', ['status'])


def downgrade() -> None:
    op.drop_index('ix_company_aliases_status', table_name='company_aliases')
    op.drop_table('company_aliases')
