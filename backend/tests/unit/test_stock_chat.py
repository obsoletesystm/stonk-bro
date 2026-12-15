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
from app.services import stock_chat


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, [NewsArticle.__table__])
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


def test_no_news_is_a_404_and_the_model_is_not_asked(client):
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
