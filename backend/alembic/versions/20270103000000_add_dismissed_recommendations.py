"""add the suggested alerts that were turned down

Revision ID: 20270103000000
Revises: 20270102000000
Create Date: 2027-01-03 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20270103000000'
down_revision = '20270102000000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'dismissed_recommendations',
        sa.Column('symbol', sa.String(10), primary_key=True),
        sa.Column('condition', sa.String(30), primary_key=True),
        sa.Column('dismissed_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table('dismissed_recommendations')
