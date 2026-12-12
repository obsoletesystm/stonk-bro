"""strip HTML from stored news text

RSS summaries were stored as HTML and shown as text on the News page. New items are cleaned
when they are collected (app.utils.text.plain_text); this cleans the rows already stored.
There is no way back: the markup is gone, so downgrade does nothing.

Revision ID: 20260216000000
Revises: 20260215000000
"""
from alembic import op
import sqlalchemy as sa

from app.utils.text import plain_text

revision = '20260216000000'
down_revision = '20260215000000'
branch_labels = None
depends_on = None

# (table, column): the text columns that held HTML
COLUMNS = [('news_articles', 'description'), ('news_articles', 'content'), ('raw_content', 'content')]


def upgrade() -> None:
    bind = op.get_bind()
    for table, column in COLUMNS:
        rows = bind.execute(sa.text(f"SELECT id, {column} FROM {table} WHERE {column} ~ '<[a-zA-Z/!]'")).fetchall()
        for row_id, value in rows:
            bind.execute(sa.text(f"UPDATE {table} SET {column} = :v WHERE id = :id"), {"v": plain_text(value), "id": row_id})


def downgrade() -> None:
    pass
