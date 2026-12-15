"""NewsAPI is searched by company name, since articles say "Telus", not "T.TO"."""
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.models.sentiment import CompanyAlias
from app.services import news_fetcher
from app.services.news_fetcher import NewsFetcher
from tests.unit.test_data_tasks import FakeCache


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[CompanyAlias.__table__])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def alias(db, name, symbol, status):
    db.add(CompanyAlias(alias=name, symbol=symbol, status=status))
    db.commit()


def yahoo(name):
    ticker = MagicMock()
    ticker.info = {"longName": name} if name else {}
    return patch("yfinance.Ticker", return_value=ticker)


def test_approved_aliases_are_used_and_pending_or_rejected_are_not(db):
    alias(db, "Telus", "T.TO", "approved")
    alias(db, "Tel", "T.TO", "pending")
    alias(db, "Telco", "T.TO", "rejected")
    with yahoo("never asked") as y:
        assert NewsFetcher(db, FakeCache()).company_names(["T.TO"]) == {"T.TO": ["Telus"]}
    y.assert_not_called()


def test_falls_back_to_the_yahoo_name_and_then_to_nothing(db):
    f = NewsFetcher(db, FakeCache())
    with yahoo("iShares Core Equity ETF Portfolio"):
        assert f.company_names(["XEQT.TO"]) == {"XEQT.TO": ["iShares Core Equity ETF Portfolio", "XEQT"]}
    with yahoo("TELUS Corporation"):
        assert f.company_names(["T.TO"]) == {"T.TO": ["TELUS"]}  # "T" is too short to search  # legal suffix dropped
    with yahoo(None):
        assert f.company_names(["ZZZ"]) == {"ZZZ": []}
    with patch("yfinance.Ticker", side_effect=RuntimeError("offline")):
        assert f.company_names(["ZZZ"]) == {"ZZZ": []}


def search(db, symbols, articles, names):
    response = MagicMock()
    response.json.return_value = {"status": "ok", "articles": articles}
    with patch.object(news_fetcher.settings, "NEWS_API_KEY", "key", create=True), \
         patch.object(news_fetcher.requests, "get", return_value=response) as get, \
         patch.object(NewsFetcher, "company_names", return_value=names):
        return NewsFetcher(db, FakeCache()).fetch_from_newsapi(symbols=symbols), get.call_args.kwargs["params"]["q"]


def article(title):
    return {"title": title, "description": "", "url": "https://x/" + title, "publishedAt": "2026-12-01T12:00:00Z", "source": {"name": "s"}}


def test_query_uses_quoted_names_and_the_ticker_when_no_name_is_known(db):
    _, q = search(db, ["T.TO", "ZZZ"], [], {"T.TO": ["Telus"], "ZZZ": []})
    assert q == '"Telus" OR ZZZ'


def test_a_long_search_is_split_to_fit_newsapi(db):
    names = {f"S{i}": [f"Company number {i:02d} with a long name"] for i in range(30)}
    response = MagicMock()
    response.json.side_effect = [{"status": "error"}] + [{"status": "ok", "articles": [article(f"a{i}")]} for i in range(9)]
    with patch.object(news_fetcher.settings, "NEWS_API_KEY", "key", create=True), \
         patch.object(news_fetcher.requests, "get", return_value=response) as get, \
         patch.object(NewsFetcher, "company_names", return_value=names):
        found = NewsFetcher(db, FakeCache()).fetch_from_newsapi(symbols=list(names))
    queries = [c.kwargs["params"]["q"] for c in get.call_args_list]
    assert len(queries) > 1 and all(len(q) <= 500 for q in queries)
    assert " OR ".join(queries) == " OR ".join(f'"{n}"' for (n,) in names.values())
    assert len(found) == len(queries) - 1  # one failed group does not lose the others


def test_an_article_without_a_web_link_is_skipped(db):
    bad = {**article("Telus bad link"), "url": "javascript:alert(1)"}
    found, _ = search(db, ["T.TO"], [bad, article("Telus fine")], {"T.TO": ["Telus"]})
    assert [a["title"] for a in found] == ["Telus fine"]


def test_articles_are_linked_by_name_or_ticker(db):
    found, _ = search(db, ["T.TO", "XEQT.TO"], [article("Telus raises its dividend"), article("XEQT.TO hits a high"), article("Unrelated")],
                      {"T.TO": ["Telus"], "XEQT.TO": []})
    assert [a["symbols"] for a in found] == [["T.TO"], ["XEQT.TO"], []]


def test_an_explicit_query_skips_the_name_lookup(db):
    with patch.object(news_fetcher.settings, "NEWS_API_KEY", "key", create=True), \
         patch.object(news_fetcher.requests, "get", return_value=MagicMock(json=lambda: {"status": "ok", "articles": []})), \
         patch.object(NewsFetcher, "company_names") as names:
        NewsFetcher(db, FakeCache()).fetch_from_newsapi(symbols=["T.TO"], query="TSX stocks")
    names.assert_not_called()


def test_score_unscored_scores_only_unscored_articles_and_survives_a_failure(db):
    from datetime import datetime
    from app.models.news import NewsArticle
    Base.metadata.create_all(db.get_bind(), tables=[NewsArticle.__table__])

    def row(n, analyzed=None):
        return NewsArticle(article_id=n, source="newsapi", title=n, url="u", published_at=datetime(2026, 12, 1), analyzed_at=analyzed)
    db.add_all([row("new1"), row("new2"), row("done", datetime(2026, 12, 2))])
    db.commit()
    result = {"normalized_score": 0.5, "label": "positive", "confidence": 0.9, "components": {}}
    analyzer = MagicMock()
    analyzer.analyze_article.side_effect = [RuntimeError("ollama down"), result]
    fetcher = NewsFetcher(db, FakeCache())
    fetcher.sentiment_analyzer = analyzer
    assert fetcher.score_unscored() == 1
    scored = {a.article_id: a.sentiment_score for a in db.query(NewsArticle)}
    assert sum(v == 0.5 for v in scored.values()) == 1 and analyzer.analyze_article.call_count == 2


def test_score_unscored_keeps_finished_work_and_stops_on_the_soft_time_limit(db):
    from datetime import datetime
    from celery.exceptions import SoftTimeLimitExceeded
    from app.models.news import NewsArticle
    Base.metadata.create_all(db.get_bind(), tables=[NewsArticle.__table__])
    for n, day in (("a", 3), ("b", 2), ("c", 1)):  # newest first: a, b, c
        db.add(NewsArticle(article_id=n, source="newsapi", title=n, url="u", published_at=datetime(2026, 12, day)))
    db.commit()
    ok = {"normalized_score": 0.1, "label": "neutral", "confidence": 0.5, "components": {}}
    analyzer = MagicMock()
    analyzer.analyze_article.side_effect = [ok, SoftTimeLimitExceeded(), ok]
    fetcher = NewsFetcher(db, FakeCache())
    fetcher.sentiment_analyzer = analyzer
    with pytest.raises(SoftTimeLimitExceeded):
        fetcher.score_unscored()
    assert analyzer.analyze_article.call_count == 2  # c was never tried
    done = {a.article_id for a in db.query(NewsArticle).filter(NewsArticle.analyzed_at.isnot(None))}
    assert done == {"a"}


def test_a_company_name_is_looked_up_once_and_a_failed_lookup_is_not_remembered(db):
    cache = FakeCache()
    with yahoo("TELUS Corporation") as y:
        assert NewsFetcher(db, cache).company_names(["T.TO"]) == {"T.TO": ["TELUS"]}
        assert NewsFetcher(db, cache).company_names(["T.TO"]) == {"T.TO": ["TELUS"]}  # a later run
    assert y.call_count == 1
    assert list(cache.stored) == ["company_name:T.TO"]

    with patch("yfinance.Ticker", side_effect=RuntimeError("offline")):
        assert NewsFetcher(db, cache).company_names(["ZZZ"]) == {"ZZZ": []}
    assert "company_name:ZZZ" not in cache.stored
    with yahoo(None):  # Yahoo answered, but has no name
        assert NewsFetcher(db, cache).company_names(["ZZZ"]) == {"ZZZ": []}
    assert "company_name:ZZZ" not in cache.stored
    with yahoo("Zed Inc") as y:  # Yahoo is back: the next run asks again
        assert NewsFetcher(db, cache).company_names(["ZZZ"]) == {"ZZZ": ["Zed"]}
    assert y.call_count == 1


def test_a_cache_that_is_down_falls_back_to_yahoo(db):
    broken = MagicMock()
    broken.get.side_effect = ConnectionError("redis down")
    broken.setex.side_effect = ConnectionError("redis down")
    with yahoo("Telus Corp"):
        assert NewsFetcher(db, broken).company_names(["T.TO"]) == {"T.TO": ["Telus"]}


def test_html_in_a_newsapi_description_is_stored_as_text(db):
    html_article = {**article("Telus news"), "description": "<p>Telus <b>raises</b> its dividend &amp; more</p>", "content": "<i>full</i> text"}
    found, _ = search(db, ["T.TO"], [html_article], {"T.TO": ["Telus"]})
    assert (found[0]["description"], found[0]["content"]) == ("Telus raises its dividend & more", "full text")
