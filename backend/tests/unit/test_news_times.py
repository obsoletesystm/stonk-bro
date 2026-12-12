"""News times are stored as UTC without a zone, and must be sent marked as UTC."""
from datetime import datetime, timedelta

from app.schemas.news import NewsArticleResponse


def test_news_times_are_marked_as_utc():
    stored = datetime(2026, 1, 2, 3, 4)
    article = NewsArticleResponse(id=1, article_id="a", source="s", title="t", url="u",
                                  published_at=stored, created_at=stored)
    assert article.published_at.utcoffset() == timedelta(0)
    assert article.model_dump(mode="json")["published_at"] == "2026-01-02T03:04:00Z"
