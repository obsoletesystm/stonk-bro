"""Adding a holding the way the UI does: portfolio in the path, no portfolio_id in the body."""
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import portfolio
from app.core.db import Base, get_db
from app.models.portfolio import Portfolio, PortfolioHolding, Transaction


@pytest.fixture(autouse=True)
def priced(monkeypatch):  # no call to Yahoo: every symbol has a price here
    monkeypatch.setattr(portfolio, "require_price", lambda symbol: None)


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[Portfolio.__table__, PortfolioHolding.__table__, Transaction.__table__])
    Session = sessionmaker(bind=engine)
    with Session() as s:
        s.add(Portfolio(name="t"))
        s.commit()

    def override():
        with Session() as s:
            yield s

    app = FastAPI()
    app.include_router(portfolio.router, prefix="/portfolio")
    app.dependency_overrides[get_db] = override
    with patch.object(portfolio, "queue_history_if_missing") as queued:
        client = TestClient(app)
        client.queued = queued
        yield client


def test_add_holding_without_portfolio_id_in_body(client):
    # purchase_date is sent by the form and ignored
    r = client.post("/portfolio/1/holdings", json={
        "symbol": "aapl", "shares": 10, "average_cost": 150.5, "purchase_date": "2026-12-11",
    })
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["symbol"], body["portfolio_id"], body["shares"]) == ("AAPL", 1, 10)
    client.queued.assert_called_once()
    assert client.queued.call_args.args[1] == "AAPL"  # first holding of a symbol queues its price history


def test_add_holding_to_missing_portfolio_is_404(client):
    r = client.post("/portfolio/99/holdings", json={"symbol": "AAPL", "shares": 1, "average_cost": 2})
    assert r.status_code == 404


def test_listing_holdings_returns_them_without_asking_yahoo(client):
    client.post("/portfolio/1/holdings", json={"symbol": "AAPL", "shares": 10, "average_cost": 150.5})
    with patch("yfinance.Ticker", side_effect=AssertionError("must not call Yahoo")):
        r = client.get("/portfolio/1/holdings")
    assert r.status_code == 200
    (row,) = r.json()
    assert (row["symbol"], row["shares"], row["current_price"]) == ("AAPL", 10, None)  # prices come from /performance
    assert client.get("/portfolio/99/holdings").status_code == 404
