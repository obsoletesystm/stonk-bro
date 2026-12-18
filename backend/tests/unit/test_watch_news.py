"""Penny stock watch list news pass: names, the candidate feeds, links, catalyst tags and the ranking."""
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.models.news import NewsArticle
from app.models.sentiment import ContentStockMention, RawContent
from app.services import watch, watch_news as wn
from app.services.news_aggregator import NewsAggregatorService
from tests.unit.test_news_aggregator_filter import feed
from tests.unit.test_watch import FakeRedis

NOW = datetime(2026, 12, 18, 21, 0)


@compiles(BigInteger, "sqlite")
def _bigint_as_integer(type_, compiler, **kw):
    return "INTEGER"  # SQLite only autoincrements INTEGER primary keys


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, [RawContent.__table__, ContentStockMention.__table__, NewsArticle.__table__])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def add(db, title, hours_ago=1, content="", url="https://x/a", source="news"):
    row = RawContent(source=source, source_id=title, title=title, content=content or "text", url=url,
                     collected_at=NOW - timedelta(hours=hours_ago), created_at=NOW - timedelta(hours=hours_ago))
    db.add(row)
    db.commit()
    return row.id


def stock(symbol, name, rel=3.0, **extra):
    return {"symbol": symbol, "name": name, "exchange": "TSXV", "currency": "CAD", "price": 0.5, "market_cap": 9e6,
            "avg_volume": 400_000, "rel_volume": rel, "change_5d": 0.1, **extra}


def test_a_name_loses_its_legal_suffix_and_too_short_or_ordinary_names_are_skipped():
    p = wn.search_name("Stallion Uranium Corp.")
    assert p.search("Stallion Uranium reports drill results") and p.search("STALLION URANIUM, a miner")
    assert not p.search("Stallion Uraniums") and not p.search("A stallion near the uranium mine")
    assert wn.search_name("Manhattan Uranium Discovery Ltd").search("Manhattan Uranium Discovery Corp. announces")
    assert wn.search_name("Global Inc") is None and wn.search_name("Gold Corp") is None  # everyday words
    assert wn.search_name("AB Ltd") is None and wn.search_name(None) is None
    assert wn.search_name("Evotec SE").search("Evotec reports results")  # a foreign suffix goes too


def test_the_candidate_feed_keeps_items_naming_the_company_and_drops_loose_ones(db):
    pattern = wn.search_name("Stallion Uranium Corp.")
    agg = NewsAggregatorService()
    agg.session = MagicMock()
    # no finance word in the first title, and the second is about another company
    agg.session.get.return_value = MagicMock(content=feed("Stallion Uranium year in review", "Why Nvidia shares surged today"))
    with patch("app.services.news_aggregator.save_raw_content", return_value=True) as save, \
         patch("app.services.news_aggregator.time.sleep"):
        stats = agg.parse_feed(db, "https://x/rss", "Yahoo Finance - STUD.V", company=pattern)
    assert [c.kwargs["title"] for c in save.call_args_list] == ["Stallion Uranium year in review"]
    assert stats["articles_filtered"] == 1


def test_fetch_gives_each_candidate_its_own_feed_with_its_name_and_skips_unsafe_names():
    rows = [stock("STUD.V", "Stallion Uranium Corp."), stock("GLB.TO", "Global Inc")]
    agg = MagicMock()
    agg.parse_multiple_feeds.return_value = {"a": {"articles_scraped": 2}, "b": {"error": "no entries"}}
    with patch.object(wn, "get_news_aggregator", return_value=agg):
        assert wn.fetch(None, rows) == {"feeds": 1, "new": 2}
    (feeds,) = [c.kwargs["feeds"] for c in agg.parse_multiple_feeds.call_args_list]
    assert [f["url"] for f in feeds] == ["https://feeds.finance.yahoo.com/rss/2.0/headline?s=STUD.V&region=CA&lang=en-CA"]
    assert feeds[0]["company"].search("Stallion Uranium")


def test_links_use_the_title_and_opening_of_recent_news_and_write_no_stock_tags(db):
    named = add(db, "Stallion Uranium closes private placement")
    opening = add(db, "Uranium miners rally", content="Stallion Uranium said on Monday it will drill")
    deep = add(db, "Uranium miners rally again", content="x" * 400 + " Stallion Uranium is mentioned late")
    other = add(db, "Why Nvidia shares surged")
    old = add(db, "Stallion Uranium old news", hours_ago=60)
    reddit = add(db, "Stallion Uranium to the moon", source="reddit")
    redis = FakeRedis()
    rows = [stock("STUD.V", "Stallion Uranium Corp."), stock("MANU.V", "Manhattan Uranium Discovery Corp.")]
    assert wn.link(db, rows, redis, NOW) == 2
    import json
    assert json.loads(redis.data[wn.KEY]) == {"STUD.V": [named, opening]} and redis.ttl[wn.KEY] == wn.TTL
    assert db.query(ContentStockMention).count() == 0 and db.query(NewsArticle).count() == 0  # Trending is untouched
    assert {deep, other, old, reddit}.isdisjoint(json.loads(redis.data[wn.KEY])["STUD.V"])


def test_articles_come_newest_first_and_a_missing_redis_gives_none(db):
    old, new = add(db, "Stallion Uranium drills", hours_ago=5), add(db, "Stallion Uranium assay", hours_ago=1)
    redis = FakeRedis()
    wn.link(db, [stock("STUD.V", "Stallion Uranium Corp.")], redis, NOW)
    got = wn.articles(db, redis)["STUD.V"]
    assert [a["title"] for a in got] == ["Stallion Uranium assay", "Stallion Uranium drills"]
    assert wn.articles(db, FakeRedis()) == {}


@pytest.mark.parametrize("title,expected", [
    ("Stallion closes acquisition financing", ["financing", "acquisition"]),
    ("Drill results: 12 g/t gold over 3 m", ["drill or assay results"]),
    ("Trading halt and resume trading notice", ["halt or resume"]),
])
def test_a_headline_gets_every_tag_whose_keyword_it_has(title, expected):
    assert wn.summarize([{"title": title}])["catalysts"] == expected


def test_a_keyword_must_start_a_word():
    assert wn.tags("Drilling update") == ["drill or assay results"]  # a longer word that starts with the keyword
    assert wn.tags("Asphalt Resources reports a quarterly loss") == ["earnings"]  # "halt" inside "asphalt" is not a halt
    assert wn.tags("Company issues warranty terms") == []


def test_the_combined_pattern_finds_any_candidate_and_is_none_without_candidates():
    pattern = wn.combined([stock("A", "Stallion Uranium Corp."), stock("B", "Manhattan Uranium Discovery Corp."), stock("C", "Global Inc")])
    assert pattern.search("Stallion Uranium closes") and pattern.search("manhattan uranium discovery drills")
    assert not pattern.search("Global markets fall") and wn.combined([stock("C", "Global Inc")]) is None


def test_a_headline_with_no_keyword_is_other_and_the_same_headline_counts_once():
    news = wn.summarize([{"title": "Company update"}, {"title": " company update "}, {"title": "Annual meeting"}])
    assert news["catalysts"] == ["other"] and news["articles"] == 2
    assert wn.summarize([]) == {"articles": 0, "catalysts": [], "latest": []}


def articles_for(**counts):
    return {s: [{"title": f"{s} headline {i}", "url": "u", "published_at": NOW} for i in range(n)] for s, n in counts.items()}


def test_stocks_on_the_news_rank_first_news_without_volume_does_not_and_a_runner_stays():
    client = FakeRedis()
    client.set(watch.KEY, __import__("json").dumps({"scanned_at": NOW.isoformat(), "max_price": 5, "min_volume": 100000, "rows": [
        stock("QUIET", "Quiet Corp", rel=30.0),                   # huge volume, no news
        stock("BURST", "Burst Corp", rel=1.5),                    # news but under twice the usual volume
        stock("BOTH", "Both Corp", rel=3.0),                      # on the news: score 3 x 2 = 6
        stock("RAN", "Ran Corp", rel=4.0, change_5d=0.9),         # on the news: score 4 x 3 = 12, already up 90%
        stock("ONE", "One Corp", rel=9.0),                        # one headline is not enough
    ]}))
    got = watch.listing(None, None, 60, client, articles_for(BURST=5, BOTH=2, RAN=3, ONE=1))["stocks"]
    assert [s["symbol"] for s in got] == ["RAN", "BOTH", "QUIET", "ONE", "BURST"]
    assert "Already ran" in got[0]["flags"] and got[0]["articles"] == 3 and len(got[0]["latest"]) == 2


def test_flags_for_financing_news_and_a_trading_halt_come_from_the_catalysts():
    row = dict(stock("X", "X Corp"), avg_volume=900_000, market_cap=9e8, price=2.0)
    assert watch.flags(row) == []
    assert watch.flags(row, ["financing", "halt or resume"]) == ["Financing news", "Halt news"]


def _task_setup(monkeypatch, scan):
    """Fake what the content processing task and the link task call. Returns what they were called with."""
    from app.services import content_processor, sentiment_service
    from app.tasks import sentiment_tasks

    seen = {"queued": []}
    monkeypatch.setattr(watch, "load", lambda: scan)
    monkeypatch.setattr(sentiment_service, "get_sentiment_analyzer", lambda: "analyzer")
    monkeypatch.setattr(content_processor, "process_unprocessed", lambda db, analyzer, size, skip_names=None: seen.update(skip=skip_names) or {"processed": 0})
    monkeypatch.setattr(wn, "link", lambda db, rows: seen.update(linked=rows) or 4)
    monkeypatch.setattr(sentiment_tasks.build_trending_digests_task, "delay", lambda: seen["queued"].append("digests"))
    monkeypatch.setattr(sentiment_tasks.watch_link_task, "delay", lambda: seen["queued"].append("link"))
    monkeypatch.setattr(sentiment_tasks.process_unprocessed_content_task.__class__, "db", object(), raising=False)
    return sentiment_tasks, seen


def test_the_processing_task_keeps_watch_stocks_out_of_the_name_call_and_queues_the_link(monkeypatch):
    tasks, seen = _task_setup(monkeypatch, {"rows": [stock("STUD.V", "Stallion Uranium Corp.")]})
    tasks.process_unprocessed_content_task.run()
    assert seen["skip"].search("Stallion Uranium closes placement") and not seen["skip"].search("Acme Mining")
    assert seen["queued"] == ["digests", "link"]


def test_the_processing_task_without_a_scan_skips_nothing(monkeypatch):
    tasks, seen = _task_setup(monkeypatch, None)
    tasks.process_unprocessed_content_task.run()
    assert seen["skip"] is None


def test_the_link_task_links_the_scan_and_skips_without_one(monkeypatch):
    rows = [stock("STUD.V", "Stallion Uranium Corp.")]
    tasks, seen = _task_setup(monkeypatch, {"rows": rows})
    monkeypatch.setattr(tasks.watch_link_task.__class__, "db", object(), raising=False)
    assert tasks.watch_link_task.run() == {"status": "success", "linked": 4} and seen["linked"] == rows
    monkeypatch.setattr(watch, "load", lambda: None)
    assert tasks.watch_link_task.run() == {"status": "skipped", "reason": "no_scan"}
