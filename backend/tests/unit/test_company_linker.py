"""Company alias audit flow: Ollama proposes, a human approves, approved names link content."""
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy import event
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import company_aliases
from app.core.db import Base, get_db
from app.models.alert import Alert
from app.models.news import NewsArticle
from app.models.portfolio import Portfolio, PortfolioHolding
from app.models.sentiment import CompanyAlias, ContentStockMention, RawContent, Stock
from app.services.company_linker import build_matcher, match_aliases, propose_aliases
from app.services.content_processor import process_unprocessed


@compiles(BigInteger, "sqlite")
def _bigint_as_integer(type_, compiler, **kw):
    return "INTEGER"


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    tables = [m.__table__ for m in (Portfolio, PortfolioHolding, Alert, RawContent, Stock, ContentStockMention, CompanyAlias, NewsArticle)]
    Base.metadata.create_all(engine, tables=tables)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def client(db):
    app = FastAPI()
    app.include_router(company_aliases.router, prefix="/company-aliases")
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def fake_analyzer(companies=(), sentiment=None):
    a = MagicMock()
    a.extract_companies.return_value = list(companies)
    a.analyze_text.return_value = sentiment or {"label": "positive", "score": 0.9, "confidence": 0.9, "normalized_score": 0.9}
    return a


def add_news(db, text):
    row = RawContent(source="news", source_id=f"n{db.query(RawContent).count()}", content=text,
                     collected_at=datetime.now(timezone.utc), processed=False)
    db.add(row)
    db.commit()
    return row


def test_proposals_are_pending_and_repeats_only_count(db):
    a = fake_analyzer([{"name": "Apple", "ticker": "AAPL"}, {"name": "Junk", "ticker": "not a ticker"}])
    assert propose_aliases(db, a, "x") == 1
    assert propose_aliases(db, a, "x") == 0
    alias = db.query(CompanyAlias).one()
    assert (alias.alias, alias.symbol, alias.status, alias.seen_count) == ("Apple", "AAPL", "pending", 2)


def test_only_approved_aliases_match_whole_words_case_sensitive(db):
    db.add_all([
        CompanyAlias(alias="Apple", symbol="AAPL", status="approved"),
        CompanyAlias(alias="Target", symbol="TGT", status="pending"),
        CompanyAlias(alias="Visa", symbol="V", status="rejected"),
    ])
    db.commit()
    m = build_matcher(db)
    assert match_aliases("Apple beats estimates", m) == {"AAPL": "company_name"}
    assert match_aliases("Pineapple and apple pie", m) == {}
    assert match_aliases("Target and Visa", m) == {}


def test_no_approved_aliases_means_no_matcher(db):
    assert build_matcher(db) is None


def test_full_audit_loop_news_row_gets_linked_after_approval(db, client):
    # 1. unlinked news row: proposal queued, row gets no sentiment
    first = add_news(db, "Apple beats earnings estimates")
    process_unprocessed(db, fake_analyzer([{"name": "Apple", "ticker": "AAPL"}]))
    db.refresh(first)
    assert first.sentiment_label is None
    # 2. human approves, fixing nothing
    pending = client.get("/company-aliases/").json()
    assert [p["alias"] for p in pending] == ["Apple"]
    assert client.post(f"/company-aliases/{pending[0]['id']}/approve").json()["status"] == "approved"
    # 3. the next Apple story is scored and linked
    second = add_news(db, "Apple unveils new phone")
    process_unprocessed(db, fake_analyzer())
    db.refresh(second)
    assert second.sentiment_label == "positive"
    assert db.query(Stock).one().symbol == "AAPL"
    mention = db.query(ContentStockMention).one()
    assert (mention.content_id, mention.mention_type) == (second.id, "company_name")


def test_approve_can_correct_symbol_and_reject_sticks(db, client):
    db.add_all([CompanyAlias(alias="Shopify", symbol="SHOP"), CompanyAlias(alias="Block", symbol="BLK")])
    db.commit()
    ids = {a.alias: a.id for a in db.query(CompanyAlias)}
    r = client.post(f"/company-aliases/{ids['Shopify']}/approve", json={"symbol": "shop.to"})
    assert r.json()["symbol"] == "SHOP.TO"
    assert client.post(f"/company-aliases/{ids['Block']}/reject").json()["status"] == "rejected"
    assert client.get("/company-aliases/").json() == []
    assert client.post("/company-aliases/999/approve").status_code == 404


def test_manual_add_is_approved_and_validates_symbol(client):
    ok = client.post("/company-aliases/", json={"alias": "Royal Bank", "symbol": "ry.to"})
    assert (ok.status_code, ok.json()["status"], ok.json()["symbol"]) == (201, "approved", "RY.TO")
    assert client.post("/company-aliases/", json={"alias": "X Corp", "symbol": "not valid"}).status_code == 422


def test_alias_rows_are_written_only_after_the_last_ollama_call(db):
    # A batch holds its row locks until it commits. Writing aliases while Ollama is still
    # working (minutes) would make a reviewer's Approve on the same row wait that long.
    order = []
    event.listen(db.get_bind(), "before_cursor_execute",
                 lambda conn, cur, stmt, *a: order.append("write") if stmt.lstrip().upper().startswith(("INSERT INTO COMPANY_ALIASES", "UPDATE COMPANY_ALIASES")) else None)
    analyzer = fake_analyzer([{"name": "Apple", "ticker": "AAPL"}])
    analyzer.extract_companies.side_effect = lambda text: order.append("ollama") or [{"name": "Apple", "ticker": "AAPL"}]
    add_news(db, "Apple one")
    add_news(db, "Apple two")
    stats = process_unprocessed(db, analyzer)
    assert order.count("ollama") == 2 and "write" in order
    assert order.index("write") > max(i for i, x in enumerate(order) if x == "ollama")
    assert stats["proposed"] == 1
    assert db.query(CompanyAlias).one().seen_count == 2
