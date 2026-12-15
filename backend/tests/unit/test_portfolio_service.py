"""Buy/sell math in PortfolioService, on in-memory SQLite."""
import json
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
from app.services.portfolio_service import PortfolioService, currency_of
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
        PortfolioHolding(portfolio_id=1, symbol="UP.TO", shares=10, average_cost=100),    # priced at 120
        PortfolioHolding(portfolio_id=1, symbol="DOWN.TO", shares=5, average_cost=40),    # lookup fails
    ])
    db.commit()

    def ticker(symbol):
        if symbol == "DOWN.TO":
            raise RuntimeError("yahoo is down")
        t = MagicMock()
        t.history.return_value = priced(120.0)
        return t

    with patch("app.services.data_fetcher.yf.Ticker", side_effect=ticker), patch.object(DataFetcher, "_rate_limit"):
        perf = PortfolioService.get_portfolio_performance(db, 1, cache=FakeCache())

    rows = {h.symbol: h for h in perf.holdings}
    assert (rows["UP.TO"].current_price, rows["UP.TO"].gain_loss) == (120.0, 200.0)
    down = rows["DOWN.TO"]
    assert (down.current_price, down.current_value, down.gain_loss, down.gain_loss_percent) == (None, None, None, None)
    # DOWN is in the totals at its cost (5 * 40), so it is neither a gain nor a loss
    assert perf.total_value == 1200.0 + 200.0
    assert perf.total_cost == 1000.0 + 200.0
    assert perf.total_gain_loss == 200.0


def test_prices_are_fetched_once_per_cache_window_not_once_per_request(db):
    db.add(PortfolioHolding(portfolio_id=1, symbol="UP.TO", shares=10, average_cost=100))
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
    db.add(PortfolioHolding(portfolio_id=1, symbol="DOWN.TO", shares=1, average_cost=10))
    db.commit()
    cache = FakeCache()
    with patch("app.services.data_fetcher.yf.Ticker", side_effect=RuntimeError("down")) as ticker, patch.object(DataFetcher, "_rate_limit"):
        PortfolioService.get_portfolio_performance(db, 1, cache=cache)
        PortfolioService.get_portfolio_performance(db, 1, cache=cache)
    assert ticker.call_count == 2 and cache.stored == {}


def test_a_failed_lookup_uses_the_last_price_so_the_total_does_not_jump(db):
    db.add(PortfolioHolding(portfolio_id=1, symbol="A.TO", shares=2, average_cost=10))
    db.commit()
    cache = FakeCache()
    up = MagicMock()
    up.history.return_value = pd.DataFrame(
        {"Open": [15.0], "High": [15.0], "Low": [15.0], "Close": [15.0], "Volume": [100]},
        index=pd.date_range("2026-12-01", periods=1, tz="UTC"))
    with patch.object(DataFetcher, "_rate_limit"):
        with patch("app.services.data_fetcher.yf.Ticker", return_value=up):
            PortfolioService.get_portfolio_performance(db, 1, cache=cache)
        del cache.stored["stock:A.TO:quote"]  # the five minutes are over
        fetched = json.loads(cache.stored["stock:A.TO:last_quote"])["fetched_at"]
        for down in ({"side_effect": RuntimeError("down")},
                     {"return_value": MagicMock(history=MagicMock(return_value=pd.DataFrame()))}):
            with patch("app.services.data_fetcher.yf.Ticker", **down):
                later = PortfolioService.get_portfolio_performance(db, 1, cache=cache)
                assert later.total_value == 30
                assert later.prices_as_of.isoformat() == fetched  # the old price keeps its old time


def test_a_portfolio_request_does_not_sleep_between_holdings(db):
    db.add_all([PortfolioHolding(portfolio_id=1, symbol="A.TO", shares=1, average_cost=10),
                PortfolioHolding(portfolio_id=1, symbol="B.TO", shares=1, average_cost=10)])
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


# Currency: totals are in CAD

@pytest.mark.parametrize("symbol, currency", [
    ("XEQT.TO", "CAD"), ("ABC.V", "CAD"), ("ABC.CN", "CAD"), ("ABC.NE", "CAD"), ("xeqt.to", "CAD"),
    ("NVDA", "USD"), ("BRK-B", "USD"), ("TO", "USD"),
])
def test_currency_comes_from_the_exchange_suffix(symbol, currency):
    assert currency_of(symbol) == currency


def performance(db, prices, cache=None):
    """The portfolio's performance with Yahoo answering from `prices` (symbol: close; a missing symbol fails)."""
    def ticker(symbol):
        if symbol not in prices:
            raise RuntimeError("yahoo is down")
        t = MagicMock()
        t.history.return_value = priced(prices[symbol])
        return t

    with patch("app.services.data_fetcher.yf.Ticker", side_effect=ticker) as yahoo, patch.object(DataFetcher, "_rate_limit"):
        return PortfolioService.get_portfolio_performance(db, 1, cache=cache or FakeCache()), yahoo


def test_a_usd_holding_is_converted_into_the_cad_totals(db):
    db.add_all([
        PortfolioHolding(portfolio_id=1, symbol="UP.TO", shares=10, average_cost=100),   # CAD: 1000 cost, 1200 value
        PortfolioHolding(portfolio_id=1, symbol="NVDA", shares=10, average_cost=100),    # USD: 1000 cost, 1200 value
    ])
    db.commit()
    perf, _ = performance(db, {"UP.TO": 120.0, "NVDA": 120.0, "USDCAD=X": 1.5})

    assert perf.currency == "CAD" and perf.usd_cad_rate == 1.5 and perf.unconverted_symbols == []
    assert perf.total_cost == 1000.0 + 1000.0 * 1.5
    assert perf.total_value == 1200.0 + 1200.0 * 1.5
    assert perf.total_gain_loss == 200.0 + 200.0 * 1.5
    assert perf.total_gain_loss_percent == pytest.approx(perf.total_gain_loss / perf.total_cost * 100)
    # A row stays in its own currency, and says which
    rows = {h.symbol: h for h in perf.holdings}
    assert (rows["NVDA"].currency, rows["NVDA"].current_value, rows["NVDA"].gain_loss) == ("USD", 1200.0, 200.0)
    assert rows["UP.TO"].currency == "CAD"


def test_an_unpriced_usd_holding_counts_at_its_cost_in_cad(db):
    db.add(PortfolioHolding(portfolio_id=1, symbol="NVDA", shares=10, average_cost=100))
    db.commit()
    perf, _ = performance(db, {"USDCAD=X": 1.5})  # no NVDA price
    assert (perf.total_cost, perf.total_value, perf.total_gain_loss) == (1500.0, 1500.0, 0.0)


def test_without_a_rate_usd_holdings_are_left_out_of_the_totals_and_named(db):
    db.add_all([
        PortfolioHolding(portfolio_id=1, symbol="UP.TO", shares=10, average_cost=100),
        PortfolioHolding(portfolio_id=1, symbol="NVDA", shares=10, average_cost=100),
    ])
    db.commit()
    perf, _ = performance(db, {"UP.TO": 120.0, "NVDA": 120.0})  # the rate lookup fails
    assert perf.usd_cad_rate is None and perf.unconverted_symbols == ["NVDA"]
    assert (perf.total_cost, perf.total_value) == (1000.0, 1200.0)  # the CAD holding only
    assert perf.holdings_count == 2 and len(perf.holdings) == 2  # the row is still shown


def test_a_cad_only_portfolio_never_asks_for_a_rate(db):
    db.add(PortfolioHolding(portfolio_id=1, symbol="UP.TO", shares=10, average_cost=100))
    db.commit()
    perf, yahoo = performance(db, {"UP.TO": 120.0})
    assert [c.args[0] for c in yahoo.call_args_list] == ["UP.TO"]
    assert perf.usd_cad_rate is None and perf.total_value == 1200.0


def add_tx(db, kind, shares, day, symbol="T.TO"):
    db.add(Transaction(portfolio_id=1, symbol=symbol, transaction_type=kind, shares=shares, price_per_share=1,
                       total_amount=shares, transaction_date=datetime(2026, 12, day, 15, tzinfo=timezone.utc)))
    db.commit()


def test_dividend_shares_count_only_what_was_held_before_the_ex_date(db):
    from datetime import date
    add_tx(db, TransactionType.BUY, 10, 1)
    add_tx(db, TransactionType.BUY, 2.5, 4)
    add_tx(db, TransactionType.SELL, 1, 9)
    add_tx(db, TransactionType.BUY, 5, 11)  # bought on the ex-date: not paid
    add_tx(db, TransactionType.BUY, 7, 14)
    add_tx(db, TransactionType.BUY, 99, 1, symbol="OTHER")
    assert PortfolioService.shares_before(db, "t.to", date(2026, 12, 11)) == 11.5
    assert PortfolioService.shares_before(db, "T.TO", date(2026, 12, 1)) == 0  # nothing held yet
    assert PortfolioService.shares_before(db, "NONE", date(2026, 12, 11)) == 0


def test_a_holding_with_no_transactions_counts_at_its_current_shares(db):
    from datetime import date
    db.add(PortfolioHolding(portfolio_id=1, symbol="T.TO", shares=3, average_cost=10))
    db.commit()
    assert PortfolioService.shares_before(db, "T.TO", date(2026, 12, 11)) == 3
