"""portfolio birth_year and prior_contributions

Revision ID: 20260215000000
Revises: 20260214000000
"""
from alembic import op
import sqlalchemy as sa

revision = '20260215000000'
down_revision = '20260214000000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('portfolios', sa.Column('birth_year', sa.Integer(), nullable=True))
    op.add_column('portfolios', sa.Column('prior_contributions', sa.Numeric(18, 2), nullable=False, server_default='0'))


def downgrade() -> None:
    op.drop_column('portfolios', 'prior_contributions')
    op.drop_column('portfolios', 'birth_year')
