"""add news notices for stocks that are not held

Revision ID: 20270104000000
Revises: 20270103000000
Create Date: 2027-01-04 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20270104000000'
down_revision = '20270103000000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'news_notices',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('symbol', sa.String(20), nullable=False),
        sa.Column('message', sa.String(300), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_news_notices_symbol', 'news_notices', ['symbol'])


def downgrade() -> None:
    op.drop_table('news_notices')
