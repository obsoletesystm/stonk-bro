"""Adding a holding the way the UI does: portfolio in the path, no portfolio_id in the body."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import portfolio
from app.core.db import Base, get_db
from app.models.portfolio import Portfolio, PortfolioHolding, Transaction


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
    return TestClient(app)


def test_add_holding_without_portfolio_id_in_body(client):
    # purchase_date is sent by the form and ignored
    r = client.post("/portfolio/1/holdings", json={
        "symbol": "aapl", "shares": 10, "average_cost": 150.5, "purchase_date": "2026-12-11",
    })
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["symbol"], body["portfolio_id"], body["shares"]) == ("AAPL", 1, 10)


def test_add_holding_to_missing_portfolio_is_404(client):
    r = client.post("/portfolio/99/holdings", json={"symbol": "AAPL", "shares": 1, "average_cost": 2})
    assert r.status_code == 404
