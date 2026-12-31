"""Asking about a stock's news: what goes into the prompt, and the streamed answer."""
import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
import requests
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import news
from app.core.db import Base, get_db
from app.models.news import NewsArticle
from app.models.portfolio import Portfolio, PortfolioHolding
from app.models.stock import StockQuote
from app.services import stock_chat


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, [NewsArticle.__table__, StockQuote.__table__, Portfolio.__table__, PortfolioHolding.__table__])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def client(db):
    app = FastAPI()
    app.include_router(news.router, prefix="/news")
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def add(db, title, symbols=("ACME",), days_ago=1, description="", score=0.5):
    db.add(NewsArticle(article_id=title, source="test", title=title, description=description, url=f"https://x/{title}",
                       published_at=datetime.now() - timedelta(days=days_ago), symbols=list(symbols),
                       sentiment_score=score))
    db.commit()


def add_closes(db, closes, symbol="ACME"):
    start = datetime(2026, 12, 30) - timedelta(days=len(closes) - 1)
    for i, c in enumerate(closes):
        db.add(StockQuote(symbol=symbol, timestamp=start + timedelta(days=i), open=c, high=c, low=c, close=c, volume=1))
    db.commit()


def reply(*lines, status=200):
    response = MagicMock()
    response.iter_lines.return_value = [json.dumps(line).encode() for line in lines]
    response.raise_for_status.side_effect = None if status == 200 else requests.HTTPError("500")
    response.__enter__.return_value = response
    return response


def answer(*texts):
    return reply(*({"message": {"content": t}, "done": False} for t in texts), {"message": {"content": ""}, "done": True})


def lines(response):
    return [json.loads(line) for line in response.text.splitlines()]


def test_the_prompt_has_each_headline_with_its_score_and_plain_text(db):
    add(db, "Acme wins", description="<p>Big &amp; good</p>", score=0.8)
    add(db, "Acme unscored", score=None)
    system, used = stock_chat.build_prompt("ACME", db.query(NewsArticle).order_by(NewsArticle.id).all())
    assert "(+0.80; tagged ACME) Acme wins. Big & good" in system and "(not scored; tagged ACME) Acme unscored" in system
    assert len(used) == 2


def test_the_prompt_stops_before_it_outgrows_the_models_context(db):
    for i in range(25):
        add(db, f"Headline {i}", description="word " * 100)
    system, used = stock_chat.build_prompt("ACME", db.query(NewsArticle).all())
    assert 0 < len(used) < 25 and len(system) < stock_chat.MAX_NEWS_CHARS + 800


def test_the_answer_streams_after_the_sources(client, db):
    add(db, "Acme wins")
    add(db, "Other news", symbols=("OTHR",))
    with patch("app.services.stock_chat.requests.post", return_value=answer("Good ", "news.")) as post:
        r = client.post("/news/acme/ask", json={"question": "  How is it going? "})
    assert [list(m)[0] for m in lines(r)] == ["sources", "text", "text", "done"]
    assert [s["title"] for s in lines(r)[0]["sources"]] == ["Acme wins"]
    sent = post.call_args.kwargs["json"]
    assert sent["messages"][1]["content"] == "How is it going?" and "Other news" not in sent["messages"][0]["content"]


def test_no_news_and_no_prices_is_a_404_and_the_model_is_not_asked(client):
    with patch("app.services.stock_chat.requests.post") as post:
        assert client.post("/news/acme/ask", json={"question": "Why?"}).status_code == 404
    post.assert_not_called()


def test_news_older_than_the_window_is_not_used(client, db):
    add(db, "Old news", days_ago=stock_chat.DAYS + 1)
    assert client.post("/news/acme/ask", json={"question": "Why?"}).status_code == 404


def test_an_unreachable_model_is_a_503(client, db):
    add(db, "Acme wins")
    with patch("app.services.stock_chat.requests.post", side_effect=requests.ConnectionError()):
        assert client.post("/news/acme/ask", json={"question": "Why?"}).status_code == 503
    with patch("app.services.stock_chat.requests.post", return_value=reply(status=500)):
        assert client.post("/news/acme/ask", json={"question": "Why?"}).status_code == 503


def test_an_answer_that_stops_early_ends_with_an_error_line_not_done(client, db):
    add(db, "Acme wins")
    cut = reply({"message": {"content": "Good"}, "done": False})
    with patch("app.services.stock_chat.requests.post", return_value=cut):
        r = client.post("/news/acme/ask", json={"question": "Why?"})
    assert [list(m)[0] for m in lines(r)] == ["sources", "text", "error"]


@pytest.mark.parametrize("question", ["", "   ", "x" * 501])
def test_an_empty_or_long_question_is_refused(client, db, question):
    add(db, "Acme wins")
    assert client.post("/news/acme/ask", json={"question": question}).status_code == 422


def test_an_answer_cut_at_the_length_limit_ends_with_an_ellipsis(client, db):
    add(db, "Acme wins")
    cut = reply({"message": {"content": "Good and"}, "done": False},
                {"message": {"content": ""}, "done": True, "done_reason": "length"})
    with patch("app.services.stock_chat.requests.post", return_value=cut) as post:
        r = client.post("/news/acme/ask", json={"question": "Why?"})
    assert "".join(m.get("text", "") for m in lines(r)) == "Good and …" and lines(r)[-1] == {"done": True}
    assert post.call_args.kwargs["json"]["options"]["num_predict"] == stock_chat.MAX_TOKENS


def test_facts_have_the_changes_range_and_average_from_the_stored_closes(db):
    add_closes(db, [10.0] * 49 + [11.0, 12.0])  # 51 closes, last two are the rise
    text = stock_chat.facts(db, "ACME")
    assert "Last close 12.00 on Dec 30." in text and "1 day +9.1%" in text and "5 days +20.0%" in text
    assert "Range of the last 20 closes: 10.00 to 12.00." in text and "RSI(14): 100, which is overbought." in text
    assert "above its 50-day average of 10.06" in text and "holds" not in text


def test_facts_are_empty_without_prices_and_skip_what_there_is_too_little_data_for(db):
    assert stock_chat.facts(db, "ACME") == ""
    add_closes(db, [10.0, 11.0])
    text = stock_chat.facts(db, "ACME")
    assert "1 day +10.0%" in text and "5 days" not in text and "RSI" not in text and "50-day" not in text


def test_facts_add_the_holding_across_portfolios_at_its_average_cost(db):
    add_closes(db, [10.0, 12.0])
    db.add_all([Portfolio(id=1, name="a"), Portfolio(id=2, name="b")])
    db.add_all([PortfolioHolding(portfolio_id=1, symbol="ACME", shares=10, average_cost=8.0),
                PortfolioHolding(portfolio_id=2, symbol="ACME", shares=30, average_cost=12.0),
                PortfolioHolding(portfolio_id=1, symbol="OTHR", shares=99, average_cost=1.0)])
    db.commit()
    assert "holds 40 shares at an average cost of 11.00 (+9.1% against the last close)" in stock_chat.facts(db, "ACME")


def test_the_prompt_carries_the_facts_and_says_so_when_there_are_none(db):
    add(db, "Acme wins")
    articles = db.query(NewsArticle).all()
    assert "Last close 12.00" in stock_chat.build_prompt("ACME", articles, "Last close 12.00")[0]
    assert "No prices are stored." in stock_chat.build_prompt("ACME", articles)[0]
    assert "No news." in stock_chat.build_prompt("ACME", [], "Last close 12.00")[0]


def test_prices_alone_are_enough_to_ask_and_the_facts_reach_the_model(client, db):
    add_closes(db, [10.0, 12.0])
    with patch("app.services.stock_chat.requests.post", return_value=answer("Up.")) as post:
        r = client.post("/news/acme/ask", json={"question": "How is the price?"})
    assert r.status_code == 200 and lines(r)[0] == {"sources": []}
    assert "Last close 12.00" in post.call_args.kwargs["json"]["messages"][0]["content"]


def test_a_holding_with_no_cost_does_not_break_the_facts(db):
    add_closes(db, [10.0, 12.0])
    db.add_all([Portfolio(id=1, name="a"), PortfolioHolding(portfolio_id=1, symbol="ACME", shares=5, average_cost=0.0)])
    db.commit()
    assert stock_chat.facts(db, "ACME").endswith("holds 5 shares at an average cost of 0.00.")
