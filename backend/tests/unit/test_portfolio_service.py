"""Buy/sell math in PortfolioService, on in-memory SQLite."""
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.models.portfolio import Portfolio, PortfolioHolding, Transaction, TransactionType
from app.schemas.portfolio import TransactionCreate
from app.services.portfolio_service import PortfolioService


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[Portfolio.__table__, PortfolioHolding.__table__, Transaction.__table__])
    session = sessionmaker(bind=engine)()
    session.add(Portfolio(name="t"))
    session.commit()
    yield session
    session.close()


def tx(kind, shares, price, fees=0):
    return TransactionCreate(
        portfolio_id=1, symbol="aapl", transaction_type=kind, shares=shares,
        price_per_share=price, fees=fees, transaction_date=datetime.now(timezone.utc),
    )


def holding(db):
    return db.query(PortfolioHolding).one_or_none()


def test_buy_twice_averages_cost_with_fees(db):
    PortfolioService.create_transaction(db, tx(TransactionType.BUY, 10, 100, 10))
    PortfolioService.create_transaction(db, tx(TransactionType.BUY, 10, 120, 10))
    h = holding(db)
    assert h.shares == 20
    assert h.average_cost == pytest.approx(111.0)  # (1010 + 1210) / 20


def test_sell_subtracts_fees(db):
    PortfolioService.create_transaction(db, tx(TransactionType.BUY, 10, 100))
    t = PortfolioService.create_transaction(db, tx(TransactionType.SELL, 5, 110, 2))
    assert t.total_amount == pytest.approx(548.0)
    assert holding(db).shares == 5


def test_selling_float_remainder_closes_holding(db):
    # 0.1 + 0.2 - 0.3 is 5.5e-17 in float; must count as zero
    PortfolioService.create_transaction(db, tx(TransactionType.BUY, 0.1, 10))
    PortfolioService.create_transaction(db, tx(TransactionType.BUY, 0.2, 10))
    PortfolioService.create_transaction(db, tx(TransactionType.SELL, 0.3, 10))
    assert holding(db) is None


def test_oversell_rejected_and_nothing_saved(db):
    PortfolioService.create_transaction(db, tx(TransactionType.BUY, 1, 10))
    with pytest.raises(HTTPException) as e:
        PortfolioService.create_transaction(db, tx(TransactionType.SELL, 2, 10))
    assert e.value.status_code == 400
    assert db.query(Transaction).count() == 1


def test_dividend_leaves_holding_alone(db):
    PortfolioService.create_transaction(db, tx(TransactionType.BUY, 1, 10))
    PortfolioService.create_transaction(db, tx(TransactionType.DIVIDEND, 1, 1))
    assert holding(db).shares == 1
