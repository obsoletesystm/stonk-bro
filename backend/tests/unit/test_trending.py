"""Trending stocks: more distinct articles in the window than the usual rate, and a long enough match history."""
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import news
from app.core.db import Base, get_db
from app.models.alert import Alert, AlertCondition
from app.models.news import NewsArticle
from app.models.portfolio import Portfolio, PortfolioHolding
from app.models.sentiment import CompanyAlias, Stock
from app.services.trending import get_trending

NOW = datetime(2026, 12, 15, 12, 0)


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, [t.__table__ for t in (NewsArticle, CompanyAlias, PortfolioHolding, Portfolio, Alert, Stock)])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def old_alias(db, symbol, days=30):
    db.add(CompanyAlias(alias=symbol + " Inc", symbol=symbol, status="approved", created_at=NOW - timedelta(days=days)))
    db.commit()


def add(db, symbol, title, hours_ago, score=0.5):
    db.add(NewsArticle(article_id=f"{symbol}{title}{hours_ago}", source="s", title=title, url="https://x/" + title,
                       published_at=NOW - timedelta(hours=hours_ago), symbols=[symbol], sentiment_score=score))
    db.commit()


def burst(db, symbol, n, hours_ago=5, score=0.5):
    for i in range(n):
        add(db, symbol, f"{symbol} story {i}", hours_ago + i, score)


def test_a_stock_with_a_burst_of_news_trends_with_its_stats_and_articles(db):
    old_alias(db, "AAA")
    burst(db, "AAA", 6)
    add(db, "AAA", "AAA old story", 24 * 5)  # one in the baseline
    [row] = get_trending(db, now=NOW)
    assert (row["symbol"], row["recent"], row["usual"], row["ratio"]) == ("AAA", 6, 0.1, 6.0)
    assert len(row["articles"]) == 5 and row["articles"][0]["title"] == "AAA story 0"  # newest first, capped


def test_too_few_articles_or_too_small_a_rise_does_not_trend(db):
    old_alias(db, "FEW")
    old_alias(db, "STEADY")
    burst(db, "FEW", 2)
    burst(db, "STEADY", 4)
    for i in range(30):  # about 4 a window all along: 4 / 4.3 is no rise
        add(db, "STEADY", f"STEADY earlier {i}", 60 + i * 10)
    assert get_trending(db, now=NOW) == []


def test_the_same_story_from_several_feeds_counts_once(db):
    old_alias(db, "DUP")
    for i in range(5):
        add(db, "DUP", "Dup Story!", 5 + i)
    assert get_trending(db, now=NOW) == []  # one distinct title


def test_a_stock_matched_for_less_than_a_week_is_not_trending(db):
    old_alias(db, "NEW", days=2)  # a coverage change, not a change in the news
    burst(db, "NEW", 6)
    assert get_trending(db, now=NOW) == []


def test_a_holding_or_alert_counts_as_matched_from_its_creation(db):
    db.add(Portfolio(id=1, name="p"))
    db.add(PortfolioHolding(portfolio_id=1, symbol="HELD", shares=1, average_cost=1, created_at=NOW - timedelta(days=40)))
    db.add(Alert(symbol="ALRT", created_at=NOW - timedelta(days=1), condition=AlertCondition.PRICE_ABOVE, threshold_value=1))
    db.commit()
    burst(db, "HELD", 4)
    burst(db, "ALRT", 4)
    assert [r["symbol"] for r in get_trending(db, now=NOW)] == ["HELD"]


def test_ranking_and_the_label_from_the_sentiment_change(db):
    for s in ("BIG", "SMALL", "UP"):
        old_alias(db, s)
    burst(db, "BIG", 9)
    burst(db, "SMALL", 3)
    burst(db, "UP", 5, score=0.8)
    for i in range(3):
        add(db, "UP", f"UP before {i}", 24 * 4 + i, score=-0.1)  # baseline mean -0.1
    rows = get_trending(db, now=NOW)
    assert [r["symbol"] for r in rows] == ["BIG", "UP", "SMALL"]
    up = rows[1]
    assert up["label"] == "Turning positive" and up["sentiment_change"] == 0.9
    assert rows[0]["label"] == "Positive" and rows[0]["sentiment_change"] is None  # no baseline to compare


def test_the_endpoint_takes_the_window_and_checks_its_range(db):
    old_alias(db, "AAA")
    burst(db, "AAA", 4, hours_ago=60)  # 2.5 days ago
    app = FastAPI()
    app.include_router(news.router, prefix="/news")
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    with pytest.MonkeyPatch.context() as m:
        m.setattr("app.services.trending.datetime", type("D", (), {"utcnow": staticmethod(lambda: NOW)}))
        assert client.get("/news/trending").json() == []  # outside the 48 hours
        assert [r["symbol"] for r in client.get("/news/trending?window_hours=96").json()] == ["AAA"]
    assert client.get("/news/trending?window_hours=1").status_code == 422
