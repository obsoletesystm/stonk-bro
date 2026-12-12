"""remove cut-off HTML tags from stored news descriptions

The previous migration removes tags that have a closing ">". Articles published from RSS items
before that were cut at 1,000 characters, some in the middle of a tag, so they end in a fragment
such as '<h2 class="wp-block-h'. This removes a tag that starts and never closes, at the end of
the text. Nothing can be restored, so downgrade does nothing.

Revision ID: 20260217000000
Revises: 20260216000000
"""
from alembic import op

revision = '20260217000000'
down_revision = '20260216000000'
branch_labels = None
depends_on = None

OPEN_TAG_AT_END = "<[a-zA-Z/!][^>]*$"


def upgrade() -> None:
    op.execute(
        f"UPDATE news_articles SET description = rtrim(regexp_replace(description, '{OPEN_TAG_AT_END}', '')) "
        f"WHERE description ~ '{OPEN_TAG_AT_END}'"
    )


def downgrade() -> None:
    pass
