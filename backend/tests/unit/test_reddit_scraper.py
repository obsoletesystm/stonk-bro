"""Reddit scraper: known posts still get new comments; a failed login is retried."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services import reddit_scraper
from app.services.reddit_scraper import RedditScraperService


def _submission():
    comment = SimpleNamespace(
        body="buy", fullname="t1_new", author=None, score=1, created_utc=0,
    )
    comments = MagicMock()
    comments.list.return_value = [comment]
    return SimpleNamespace(
        subreddit=SimpleNamespace(display_name="stocks"), selftext="", title="t",
        fullname="t3_old", author=None, score=1, num_comments=5, url="u",
        created_utc=0, comments=comments, id="old",
    )


def test_known_post_still_saves_new_comments():
    # save_raw_content: post already stored (False), comment new (True)
    with patch.object(RedditScraperService, "_init_client"), \
         patch.object(reddit_scraper, "save_raw_content", side_effect=[False, True]):
        rows = RedditScraperService().scrape_submission(_submission(), db=MagicMock())
    assert [r["source_id"] for r in rows] == ["t1_new"]


def test_failed_login_is_retried_on_next_call():
    reddit_scraper._reddit_scraper = None
    with patch.object(RedditScraperService, "_init_client"):
        first = reddit_scraper.get_reddit_scraper()   # reddit stays None: login failed
        second = reddit_scraper.get_reddit_scraper()
    reddit_scraper._reddit_scraper = None
    assert first is not second
