"""Scheduled price tasks run against real DataFetcher code (yfinance and Redis faked)."""
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.portfolio import Portfolio, PortfolioHolding
from app.models.stock import StockQuote
from app.services.data_fetcher import DataFetcher
from app.services.news_fetcher import NewsFetcher
from app.tasks import data_tasks, news_tasks


class FakeCache:
    def __init__(self, stored=None):
        self.stored = dict(stored or {})

    def get(self, key):
        return self.stored.get(key)

    def setex(self, key, ttl, value):
        self.stored[key] = value


@pytest.fixture
def Session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for model in (Portfolio, PortfolioHolding, StockQuote):
        model.__table__.create(engine)
    return sessionmaker(bind=engine)


@pytest.fixture
def held_aapl(Session):
    with Session() as s:
        s.add(Portfolio(name="t"))
        s.commit()
        s.add(PortfolioHolding(portfolio_id=1, symbol="AAPL", shares=1, average_cost=1))
        s.commit()
    return Session


def yahoo(closes):
    t = MagicMock()
    t.history.return_value = pd.DataFrame(
        {"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": [10] * len(closes)},
        index=pd.date_range("2026-12-09", periods=len(closes), tz="America/New_York"),
    ) if closes else pd.DataFrame()
    return t


def run_daily(Session, ticker, cache):
    with patch.object(data_tasks, "SessionLocal", Session), \
         patch("app.services.data_fetcher.redis.from_url", return_value=cache), \
         patch("app.services.data_fetcher.yf.Ticker", return_value=ticker):
        return data_tasks.fetch_daily_data_task.run()


def test_daily_task_saves_the_last_five_days(held_aapl):
    ticker = yahoo([10.0, 11.0, 12.0])
    result = run_daily(held_aapl, ticker, FakeCache())
    assert (result["symbols_processed"], result["symbols_failed"]) == (1, 0)
    assert ticker.history.call_args.kwargs["period"] == "5d"
    with held_aapl() as s:
        assert [q.close for q in s.query(StockQuote).order_by(StockQuote.timestamp)] == [10.0, 11.0, 12.0]


def test_daily_task_ignores_yesterdays_cached_answer(held_aapl):
    # The 24h cache would otherwise be served to a job that runs every 24h
    stale = '[{"symbol": "AAPL", "timestamp": "2026-12-09T00:00:00-05:00", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1}]'
    cache = FakeCache({"stock:AAPL:history_5d_1d": stale})
    run_daily(held_aapl, yahoo([50.0]), cache)
    with held_aapl() as s:
        assert [q.close for q in s.query(StockQuote)] == [50.0]


def test_daily_task_counts_an_empty_answer_as_failed(held_aapl):
    result = run_daily(held_aapl, yahoo([]), FakeCache())
    assert (result["symbols_processed"], result["symbols_failed"]) == (0, 1)


def test_history_is_queued_once_per_symbol(Session):
    with Session() as s, patch.object(data_tasks.fetch_stock_data_task, "delay") as delay:
        data_tasks.queue_history_if_missing(s, "aapl")
        delay.assert_called_once_with("AAPL", "5y")

        s.add(StockQuote(symbol="AAPL", timestamp=pd.Timestamp("2026-12-09", tz="UTC").to_pydatetime(),
                         open=1, high=1, low=1, close=1, volume=1))
        s.commit()
        delay.reset_mock()
        data_tasks.queue_history_if_missing(s, "AAPL")
        delay.assert_not_called()


def test_queueing_history_never_breaks_adding_a_holding(Session):
    with Session() as s, patch.object(data_tasks.fetch_stock_data_task, "delay", side_effect=OSError("no broker")):
        data_tasks.queue_history_if_missing(s, "AAPL")  # must not raise


@pytest.mark.parametrize("module, classes", [
    (data_tasks, {"fetcher": DataFetcher}),
    (news_tasks, {"fetcher": NewsFetcher, "data_fetcher": DataFetcher}),
])
def test_tasks_only_call_methods_that_exist(module, classes):
    # A task calling a method its service lacks fails inside a try/except and looks like a failed symbol
    for var, method in re.findall(r"\b(\w*fetcher)\.(\w+)\(", Path(module.__file__).read_text()):
        assert hasattr(classes[var], method), f"{module.__name__} calls {var}.{method}(), which does not exist"
