"""Float to Numeric for shares and money columns

Revision ID: 20260211000000
Revises: 20260126000000
"""
from alembic import op
import sqlalchemy as sa

revision = '20260211000000'
down_revision = '20260126000000'
branch_labels = None
depends_on = None

COLUMNS = [
    ('portfolio_holdings', 'shares', 20, 8),
    ('portfolio_holdings', 'average_cost', 18, 6),
    ('transactions', 'shares', 20, 8),
    ('transactions', 'price_per_share', 18, 6),
    ('transactions', 'total_amount', 18, 6),
    ('transactions', 'fees', 18, 6),
]


def upgrade():
    for table, col, p, s in COLUMNS:
        op.alter_column(table, col, type_=sa.Numeric(p, s),
                        postgresql_using=f'round({col}::numeric, {s})')

    # Old sells stored shares*price + fees; sells receive proceeds minus fees.
    op.execute("""
        UPDATE transactions
        SET total_amount = shares * price_per_share - fees
        WHERE transaction_type = 'SELL'
    """)


def downgrade():
    for table, col, _, _ in COLUMNS:
        op.alter_column(table, col, type_=sa.Float(),
                        postgresql_using=f'{col}::double precision')
