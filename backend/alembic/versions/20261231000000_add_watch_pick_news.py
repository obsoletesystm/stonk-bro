"""add the news a watch pick had when it was listed

Revision ID: 20261231000000
Revises: 20261218000000
Create Date: 2026-12-31 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20261231000000'
down_revision = '20261218000000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('watch_picks', sa.Column('articles', sa.Integer(), nullable=True))
    op.add_column('watch_picks', sa.Column('catalysts', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('watch_picks', 'catalysts')
    op.drop_column('watch_picks', 'articles')
