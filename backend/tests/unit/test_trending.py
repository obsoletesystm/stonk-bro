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
from app.models.news import NewsArticle
from app.models.sentiment import Stock
from app.services.trending import get_trending

NOW = datetime(2026, 12, 15, 12, 0)


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, [t.__table__ for t in (NewsArticle, Stock)])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def old_alias(db, symbol, days=30):
    """The stock has a tagged article from long ago, so it has a history to compare with."""
    add(db, symbol, f"{symbol} long ago", days * 24)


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


def test_a_stock_whose_first_article_is_under_a_week_old_is_not_trending(db):
    old_alias(db, "NEW", days=2)  # newly matched: a coverage change, not a change in the news
    burst(db, "NEW", 6)
    assert get_trending(db, now=NOW) == []


def test_an_old_article_about_another_stock_gives_no_history(db):
    old_alias(db, "OTHER")
    burst(db, "NEW", 6)
    assert get_trending(db, now=NOW) == []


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


# Digests

import redis
import requests

from app.services import stock_chat, trending, trending_digest


class FakeRedis:
    def __init__(self):
        self.data = {}

    def mget(self, keys):
        return [self.data.get(k) for k in keys]

    def set(self, key, value, ex=None):
        self.data[key] = value


def trending_aaa(db):
    old_alias(db, "AAA")
    burst(db, "AAA", 4)


def fake_model(monkeypatch, text="AAA is in the news.", calls=None):
    def ask(system, question):
        if calls is not None:
            calls.append((system, question))
        if isinstance(text, Exception):
            raise text
        return iter([text])
    monkeypatch.setattr(stock_chat, "ask", ask)


def test_a_trending_stock_gets_a_digest_from_its_window_articles(db, monkeypatch):
    trending_aaa(db)
    calls, fake = [], FakeRedis()
    fake_model(monkeypatch, calls=calls)
    monkeypatch.setattr(trending_digest, "datetime", type("D", (), {"now": staticmethod(lambda tz: NOW)}))
    monkeypatch.setattr(trending, "datetime", type("D", (), {"utcnow": staticmethod(lambda: NOW)}))
    stats = trending_digest.build_all(db, fake)
    assert stats == {"trending": 1, "written": 1, "unchanged": 0, "failed": 0}
    system, question = calls[0]
    assert "AAA story 0" in system and "at most three short sentences" in system and "AAA long ago" not in system
    assert "AAA" in question and "at most three sentences" in question and "no list" in question
    rows = trending.get_trending(db, now=NOW)
    trending_digest.attach(rows, fake)
    assert rows[0]["digest"] == "AAA is in the news." and rows[0]["digest_at"].startswith("2026-12-15")


def test_the_digest_is_only_rewritten_when_the_articles_change(db, monkeypatch):
    trending_aaa(db)
    calls, fake = [], FakeRedis()
    fake_model(monkeypatch, calls=calls)
    monkeypatch.setattr(trending, "datetime", type("D", (), {"utcnow": staticmethod(lambda: NOW)}))
    trending_digest.build_all(db, fake)
    assert trending_digest.build_all(db, fake)["unchanged"] == 1 and len(calls) == 1
    add(db, "AAA", "AAA fresh story", 1)
    assert trending_digest.build_all(db, fake)["written"] == 1 and len(calls) == 2


def test_a_failed_digest_keeps_the_old_one_and_a_dead_model_stops_the_run(db, monkeypatch):
    for s in ("AAA", "BBB"):
        old_alias(db, s)
        burst(db, s, 4)
    fake = FakeRedis()
    fake.data["trending:digest:AAA"] = '{"text": "old", "ids": [], "at": "2026-12-14T00:00:00+00:00"}'
    calls = []
    fake_model(monkeypatch, text=requests.ConnectionError("down"), calls=calls)
    monkeypatch.setattr(trending, "datetime", type("D", (), {"utcnow": staticmethod(lambda: NOW)}))
    stats = trending_digest.build_all(db, fake)
    assert stats["failed"] == 1 and stats["written"] == 0 and len(calls) == 1  # stopped after the first
    assert "old" in fake.data["trending:digest:AAA"]


def test_the_list_still_works_when_redis_is_down(monkeypatch):
    class Broken:
        def mget(self, keys):
            raise redis.ConnectionError("down")
    rows = [{"symbol": "AAA"}]
    trending_digest.attach(rows, Broken())
    assert rows == [{"symbol": "AAA", "digest": None, "digest_at": None}]


def test_the_endpoint_returns_the_stored_digest(db, monkeypatch):
    trending_aaa(db)
    fake = FakeRedis()
    fake.data["trending:digest:AAA"] = '{"text": "Digest text.", "ids": [1], "at": "2026-12-15T10:00:00+00:00"}'
    monkeypatch.setattr(trending_digest, "_client", lambda: fake)
    monkeypatch.setattr(trending, "datetime", type("D", (), {"utcnow": staticmethod(lambda: NOW)}))
    app = FastAPI()
    app.include_router(news.router, prefix="/news")
    app.dependency_overrides[get_db] = lambda: db
    [row] = TestClient(app).get("/news/trending").json()
    assert row["digest"] == "Digest text." and row["articles"][0]["id"] >= 1
