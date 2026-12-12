"""Sentiment summary: a real median, and a trend that follows publish time."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.news import NewsArticle
from app.services.news_service import NewsService


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    NewsArticle.__table__.create(engine)
    for index in NewsArticle.__table__.indexes:
        index.drop(engine)  # with an index SQLite would hand rows back in date order by itself
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def add(db, n, score, hours_ago):
    db.add(NewsArticle(article_id=f"a{n}", source="x", title="t", url=f"u{n}", symbols=["ZZZ"],
                       published_at=datetime.now() - timedelta(hours=hours_ago),
                       sentiment_score=score, sentiment_label="positive" if score > 0 else "negative"))


def summary(db):
    db.commit()
    return NewsService.get_sentiment_summary(db, "ZZZ", days=7)


def test_median_of_an_even_count_is_the_middle_of_the_two(db):
    for n, score in enumerate([-0.9, -0.9, 0.9, 0.9]):
        add(db, n, score, hours_ago=n + 1)
    assert summary(db)["median_sentiment"] == 0.0


def test_median_of_an_odd_count_is_the_middle_one(db):
    for n, score in enumerate([0.1, 0.9, 0.5]):
        add(db, n, score, hours_ago=n + 1)
    assert summary(db)["median_sentiment"] == 0.5


@pytest.mark.parametrize("insert_newest_first", [True, False])
def test_trend_follows_publish_time_not_insert_order(db, insert_newest_first):
    rows = [(-0.9, 1), (-0.9, 2), (0.9, 30), (0.9, 31)]  # newer articles are worse
    for n, (score, hours) in enumerate(rows if insert_newest_first else reversed(rows)):
        add(db, n, score, hours_ago=hours)
    assert summary(db)["sentiment_trend"] == "declining"


def test_trend_improving_when_newer_articles_are_better(db):
    for n, (score, hours) in enumerate([(0.9, 1), (0.9, 2), (-0.9, 30), (-0.9, 31)]):
        add(db, n, score, hours_ago=hours)
    assert summary(db)["sentiment_trend"] == "improving"
