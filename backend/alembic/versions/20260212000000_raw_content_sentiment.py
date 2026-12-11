"""sentiment columns on raw_content

Revision ID: 20260212000000
Revises: 20260211000000
"""
from alembic import op
import sqlalchemy as sa

revision = '20260212000000'
down_revision = '20260211000000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('raw_content', sa.Column('sentiment_label', sa.String(10), nullable=True))
    op.add_column('raw_content', sa.Column('sentiment_score', sa.Float(), nullable=True))
    op.add_column('raw_content', sa.Column('sentiment_confidence', sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column('raw_content', 'sentiment_confidence')
    op.drop_column('raw_content', 'sentiment_score')
    op.drop_column('raw_content', 'sentiment_label')
