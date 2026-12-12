"""Saving news: one bad or repeated article never costs the rest of the batch."""
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.news import NewsArticle
from app.services.news_fetcher import NewsFetcher
from tests.unit.test_data_tasks import FakeCache
from datetime import datetime


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NewsArticle.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def article(n, **extra):
    return {"article_id": f"a{n}", "source": "newsapi", "title": f"title {n}", "url": f"https://x/{n}",
            "published_at": datetime(2026, 12, 11, 12), "symbols": ["T.TO"], **extra}


def ids(db):
    return sorted(i for (i,) in db.query(NewsArticle.article_id))


def test_a_repeat_inside_one_batch_is_saved_once(db):
    saved = NewsFetcher(db, FakeCache()).save_articles_with_sentiment(
        [article(1), article(2), article(1, title="same id again")], analyze_sentiment=False)
    assert saved == 2 and ids(db) == ["a1", "a2"]


def test_saved_articles_are_skipped_and_the_rest_are_kept(db):
    fetcher = NewsFetcher(db, FakeCache())
    assert fetcher.save_articles_with_sentiment([article(1)], analyze_sentiment=False) == 1
    assert fetcher.save_articles_with_sentiment([article(1), article(2)], analyze_sentiment=False) == 1
    assert ids(db) == ["a1", "a2"]


def test_an_article_saved_by_another_run_in_between_does_not_lose_the_batch(db):
    fetcher = NewsFetcher(db, FakeCache())
    fetcher.save_articles_with_sentiment([article(1)], analyze_sentiment=False)  # the other run
    with patch.object(NewsFetcher, "_existing_ids", return_value=set()):  # this run did not see it yet
        saved = fetcher.save_articles_with_sentiment([article(1), article(2), article(3)], analyze_sentiment=False)
    assert saved == 2 and ids(db) == ["a1", "a2", "a3"]


def test_articles_with_different_fields_save_together(db):
    saved = NewsFetcher(db, FakeCache()).save_articles_with_sentiment(
        [article(1), article(2, author="Ann", image_url="https://x/i.png")], analyze_sentiment=False)
    assert saved == 2
    assert db.query(NewsArticle).filter_by(article_id="a2").one().author == "Ann"


def test_each_new_article_is_scored_once_and_known_ones_are_not_scored(db):
    analyzer = MagicMock()
    analyzer.analyze_article.return_value = {"normalized_score": 0.5, "label": "positive", "confidence": 0.9, "components": {}}
    fetcher = NewsFetcher(db, FakeCache())
    fetcher.sentiment_analyzer = analyzer
    fetcher.save_articles_with_sentiment([article(1)], analyze_sentiment=False)
    saved = fetcher.save_articles_with_sentiment([article(1), article(2), article(2)], analyze_sentiment=True)
    assert saved == 1 and analyzer.analyze_article.call_count == 1  # only a2, once
    row = db.query(NewsArticle).filter_by(article_id="a2").one()
    assert (row.sentiment_label, row.sentiment_score) == ("positive", 0.5) and row.analyzed_at is not None


def test_an_empty_batch_saves_nothing(db):
    assert NewsFetcher(db, FakeCache()).save_articles_with_sentiment([]) == 0
