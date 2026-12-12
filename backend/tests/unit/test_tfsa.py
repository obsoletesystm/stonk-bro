"""TFSA contribution room and the cash movements behind it."""
from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import portfolio, tfsa
from app.core.db import Base, get_db
from app.models.portfolio import CashMovement, Portfolio, PortfolioHolding, Transaction
from app.services.tfsa import contribution_room

TODAY = date(2026, 12, 11)


def test_someone_eligible_since_2009_has_the_cumulative_cra_limit():
    r = contribution_room(1990, TODAY, [])
    assert (r["first_eligible_year"], r["total_limit"], r["contribution_room"]) == (2009, 109000, 109000)


def test_the_year_you_turn_18_starts_your_room():
    r = contribution_room(2000, TODAY, [])  # 18 in 2018: 5500 + 6000*4 + 6500 + 7000*3
    assert (r["first_eligible_year"], r["total_limit"]) == (2018, 5500 + 24000 + 6500 + 21000)
    assert contribution_room(2010, TODAY, [])["contribution_room"] == 0  # not 18 yet


def test_deposits_use_room_and_last_years_withdrawals_give_it_back_but_this_years_do_not():
    moves = [("deposit", 1000.0, date(2026, 3, 1)), ("withdrawal", 500.0, date(2025, 6, 1)), ("withdrawal", 300.0, date(2026, 6, 1))]
    r = contribution_room(1990, TODAY, moves)
    assert (r["contributions"], r["withdrawals_restored"], r["withdrawals_pending"]) == (1000, 500, 300)
    assert r["contribution_room"] == 109000 - 1000 + 500


def test_contributions_from_before_the_app_reduce_room():
    assert contribution_room(1990, TODAY, [], other_used=50000)["contribution_room"] == 59000


def test_over_contributing_is_reported():
    r = contribution_room(2000, TODAY, [("deposit", 60000.0, date(2026, 1, 1))])  # limit so far is 57000
    assert r["contribution_room"] == -3000 and r["over_contributed_by"] == 3000


def test_a_year_missing_from_the_limits_table_is_flagged_not_guessed():
    r = contribution_room(1990, date(2028, 1, 2), [])
    assert r["limits_out_of_date"] and r["limits_through"] == 2027 and r["total_limit"] == 116500


def test_the_2027_limit_is_counted_from_january_first():
    r = contribution_room(1990, date(2027, 1, 2), [])  # CRA table: 2027 is $7,500
    assert not r["limits_out_of_date"] and r["annual_limits"][-1] == {"year": 2027, "limit": 7500}
    assert r["total_limit"] == 109000 + 7500


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (Portfolio, PortfolioHolding, Transaction, CashMovement)])
    session = sessionmaker(bind=engine)()
    session.add_all([Portfolio(name="TFSA", is_tfsa=True), Portfolio(name="Cash", is_tfsa=False)])
    session.commit()
    app = FastAPI()
    app.include_router(portfolio.router, prefix="/portfolio")
    app.include_router(tfsa.router, prefix="/tfsa")
    app.dependency_overrides[get_db] = lambda: session
    yield TestClient(app)
    session.close()


def add(client, pid, kind, amount, on=None):
    return client.post(f"/portfolio/{pid}/cash-movements", json={"kind": kind, "amount": amount, "occurred_on": (on or date.today()).isoformat()})


def test_room_counts_only_tfsa_portfolios(client):
    add(client, 1, "deposit", 1000)
    add(client, 2, "deposit", 99999)  # a non-registered account is not a contribution
    room = client.get("/tfsa/room", params={"birth_year": 1990, "other_contributions": 0}).json()
    assert room["contributions"] == 1000


def test_cash_movements_can_be_added_listed_and_deleted(client):
    created = add(client, 1, "deposit", 250.5).json()
    assert client.get("/portfolio/1/cash-movements").json()[0]["amount"] == 250.5
    assert client.delete(f"/portfolio/cash-movements/{created['id']}").status_code == 204
    assert client.get("/portfolio/1/cash-movements").json() == []


def test_bad_cash_movements_are_rejected(client):
    assert add(client, 1, "deposit", 0).status_code == 422
    assert add(client, 1, "gift", 5).status_code == 422
    assert add(client, 99, "deposit", 5).status_code == 404
    assert client.get("/tfsa/room", params={"birth_year": 1800}).status_code == 422


def test_room_uses_the_birth_year_and_prior_contributions_saved_on_the_portfolio(client):
    assert client.get("/tfsa/room").status_code == 422  # nothing saved yet
    client.put("/portfolio/1", json={"birth_year": 1990, "prior_contributions": 50000})
    room = client.get("/tfsa/room").json()
    assert (room["first_eligible_year"], room["other_contributions"]) == (2009, 50000)
    assert room["contribution_room"] == room["total_limit"] - 50000
    # a query value still wins
    assert client.get("/tfsa/room", params={"birth_year": 2000}).json()["first_eligible_year"] == 2018


def test_bad_tfsa_settings_are_rejected(client):
    assert client.put("/portfolio/1", json={"birth_year": 1800}).status_code == 422
    assert client.put("/portfolio/1", json={"prior_contributions": -1}).status_code == 422


def test_deleting_a_portfolio_with_deposits_is_refused_unless_asked(client):
    add(client, 1, "deposit", 100)
    r = client.delete("/portfolio/1")
    assert r.status_code == 409 and "delete_cash_history" in r.json()["detail"]
    assert client.get("/portfolio/1/cash-movements").json()[0]["amount"] == 100  # still there
    assert client.delete("/portfolio/1", params={"delete_cash_history": "true"}).status_code == 204
    assert client.get("/portfolio/1/cash-movements").json() == []


def test_a_portfolio_without_deposits_deletes_as_before(client):
    assert client.delete("/portfolio/2").status_code == 204


def test_the_tfsa_year_turns_over_at_midnight_in_toronto_not_utc():
    from datetime import datetime, timezone
    from app.services.tfsa import today_in_toronto
    # 01:00 UTC on January 1 is 8 pm on December 31 in Toronto (UTC-5)
    assert today_in_toronto(datetime(2028, 1, 1, 1, 0, tzinfo=timezone.utc)) == date(2027, 12, 31)
    assert today_in_toronto(datetime(2028, 1, 1, 5, 30, tzinfo=timezone.utc)) == date(2028, 1, 1)
    # summer: UTC-4
    assert today_in_toronto(datetime(2027, 7, 1, 3, 30, tzinfo=timezone.utc)) == date(2027, 6, 30)
