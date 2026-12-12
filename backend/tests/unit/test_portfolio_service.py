"""Buy/sell math in PortfolioService, on in-memory SQLite."""
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pandas as pd

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.models.portfolio import Portfolio, PortfolioHolding, Transaction, TransactionType
from app.schemas.portfolio import TransactionCreate
from app.services.data_fetcher import DataFetcher
from app.services.portfolio_service import PortfolioService
from tests.unit.test_data_tasks import FakeCache


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[Portfolio.__table__, PortfolioHolding.__table__, Transaction.__table__])
    session = sessionmaker(bind=engine)()
    session.add(Portfolio(name="t"))
    session.commit()
    yield session
    session.close()


def priced(close):
    """A one day Yahoo answer, with the columns the quote cache reads."""
    return pd.DataFrame({"Open": [close], "High": [close], "Low": [close], "Close": [close], "Volume": [5]},
                        index=pd.date_range("2026-12-01", periods=1, tz="UTC"))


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


@pytest.mark.parametrize("kind", [
    TransactionType.DIVIDEND, TransactionType.SPLIT, TransactionType.TRANSFER_IN, TransactionType.TRANSFER_OUT,
])
def test_only_buy_and_sell_are_accepted_and_nothing_is_saved_for_the_rest(db, kind):
    PortfolioService.create_transaction(db, tx(TransactionType.BUY, 1, 10))
    with pytest.raises(HTTPException) as e:
        PortfolioService.create_transaction(db, tx(kind, 1, 1))
    assert e.value.status_code == 422
    assert kind.value in e.value.detail
    assert db.query(Transaction).count() == 1  # only the buy
    assert holding(db).shares == 1


def test_unpriced_holding_counts_at_cost_but_shows_no_price(db):
    from unittest.mock import MagicMock, patch

    import pandas as pd

    db.add_all([
        PortfolioHolding(portfolio_id=1, symbol="UP", shares=10, average_cost=100),    # priced at 120
        PortfolioHolding(portfolio_id=1, symbol="DOWN", shares=5, average_cost=40),    # lookup fails
    ])
    db.commit()

    def ticker(symbol):
        if symbol == "DOWN":
            raise RuntimeError("yahoo is down")
        t = MagicMock()
        t.history.return_value = priced(120.0)
        return t

    with patch("app.services.data_fetcher.yf.Ticker", side_effect=ticker), patch.object(DataFetcher, "_rate_limit"):
        perf = PortfolioService.get_portfolio_performance(db, 1, cache=FakeCache())

    rows = {h.symbol: h for h in perf.holdings}
    assert (rows["UP"].current_price, rows["UP"].gain_loss) == (120.0, 200.0)
    down = rows["DOWN"]
    assert (down.current_price, down.current_value, down.gain_loss, down.gain_loss_percent) == (None, None, None, None)
    # DOWN is in the totals at its cost (5 * 40), so it is neither a gain nor a loss
    assert perf.total_value == 1200.0 + 200.0
    assert perf.total_cost == 1000.0 + 200.0
    assert perf.total_gain_loss == 200.0


def test_prices_are_fetched_once_per_cache_window_not_once_per_request(db):
    db.add(PortfolioHolding(portfolio_id=1, symbol="UP", shares=10, average_cost=100))
    db.commit()
    t = MagicMock()
    t.history.return_value = priced(120.0)
    cache = FakeCache()
    with patch("app.services.data_fetcher.yf.Ticker", return_value=t) as ticker, patch.object(DataFetcher, "_rate_limit"):
        first = PortfolioService.get_portfolio_performance(db, 1, cache=cache)
        second = PortfolioService.get_portfolio_performance(db, 1, cache=cache)
    assert ticker.call_count == 1
    assert first.total_value == second.total_value == 1200.0


def test_a_failed_lookup_is_not_cached_so_the_next_request_tries_again(db):
    db.add(PortfolioHolding(portfolio_id=1, symbol="DOWN", shares=1, average_cost=10))
    db.commit()
    cache = FakeCache()
    with patch("app.services.data_fetcher.yf.Ticker", side_effect=RuntimeError("down")) as ticker, patch.object(DataFetcher, "_rate_limit"):
        PortfolioService.get_portfolio_performance(db, 1, cache=cache)
        PortfolioService.get_portfolio_performance(db, 1, cache=cache)
    assert ticker.call_count == 2 and cache.stored == {}


def test_a_portfolio_request_does_not_sleep_between_holdings(db):
    db.add_all([PortfolioHolding(portfolio_id=1, symbol="A", shares=1, average_cost=10),
                PortfolioHolding(portfolio_id=1, symbol="B", shares=1, average_cost=10)])
    db.commit()
    t = MagicMock()
    t.history.return_value = priced(12.0)
    with patch("app.services.data_fetcher.yf.Ticker", return_value=t), \
         patch.object(DataFetcher, "_rate_limit") as limit:
        PortfolioService.get_portfolio_performance(db, 1, cache=FakeCache())
    limit.assert_not_called()


def test_a_batch_of_quotes_still_rate_limits_by_default():
    t = MagicMock()
    t.history.return_value = priced(12.0)
    with patch("app.services.data_fetcher.yf.Ticker", return_value=t), \
         patch.object(DataFetcher, "_rate_limit") as limit:
        DataFetcher(None, FakeCache()).fetch_quote_yfinance("A")
    limit.assert_called_once()
