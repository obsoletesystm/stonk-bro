"""add when a triggered alert was seen

Revision ID: 20270102000000
Revises: 20270101000000
Create Date: 2027-01-02 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20270102000000'
down_revision = '20270101000000'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('alert_history', sa.Column('read_at', sa.DateTime(timezone=True), nullable=True))
    # Alerts that fired before this existed are not news
    op.execute('UPDATE alert_history SET read_at = CURRENT_TIMESTAMP')


def downgrade() -> None:
    op.drop_column('alert_history', 'read_at')
