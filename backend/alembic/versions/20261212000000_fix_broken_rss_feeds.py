"""fix broken default RSS feeds

Yahoo's old news feed answers 404, so it moves to the headline feed for the TSX and S&P 500.
Reuters has no public feed any more (404) and Financial Post refuses feed readers (403), so
both are switched off. The rows are kept: their history stays and they can be switched back on.

Revision ID: 20261212000000
Revises: 20260217000000
Create Date: 2026-12-12 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20261212000000'
down_revision = '20260217000000'
branch_labels = None
depends_on = None

YAHOO_OLD = 'https://finance.yahoo.com/news/rssindex'
YAHOO_NEW = 'https://feeds.finance.yahoo.com/rss/2.0/headline?s=^GSPTSE,^GSPC&region=CA&lang=en-CA'
DEAD = (
    'https://www.reutersagency.com/feed/?taxonomy=best-topics&post_type=best',
    'https://financialpost.com/feed/',
)


def _move(old: str, new: str) -> None:
    op.execute(sa.text(
        "UPDATE scraped_sources SET identifier = :new, updated_at = CURRENT_TIMESTAMP "
        "WHERE source_type = 'news' AND identifier = :old"
    ).bindparams(old=old, new=new))


def _set_active(identifier: str, active: bool) -> None:
    op.execute(sa.text(
        "UPDATE scraped_sources SET is_active = :active, updated_at = CURRENT_TIMESTAMP "
        "WHERE source_type = 'news' AND identifier = :identifier"
    ).bindparams(identifier=identifier, active=active))


def upgrade() -> None:
    _move(YAHOO_OLD, YAHOO_NEW)
    for identifier in DEAD:
        _set_active(identifier, False)


def downgrade() -> None:
    _move(YAHOO_NEW, YAHOO_OLD)
    for identifier in DEAD:
        _set_active(identifier, True)
