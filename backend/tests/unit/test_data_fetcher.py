"""DataFetcher: price rows are upserted, one bad row does not lose the rest, and the cache is honoured."""
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.stock import StockQuote
from app.services.data_fetcher import DataFetcher
from tests.unit.test_data_tasks import FakeCache


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    StockQuote.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def row(day, close, symbol="T.TO"):
    return {"symbol": symbol, "timestamp": f"2026-12-{day:02d}T05:00:00+00:00", "open": close, "high": close,
            "low": close, "close": close, "volume": 1000, "adjusted_close": close}


def test_saving_the_same_day_again_updates_the_row_instead_of_adding_one(db):
    fetcher = DataFetcher(db, FakeCache())
    assert fetcher.save_to_database([row(1, 10.0), row(2, 11.0)]) == 2
    assert fetcher.save_to_database([row(2, 12.5), row(3, 13.0)]) == 2
    closes = {q.timestamp.day: q.close for q in db.query(StockQuote)}
    assert closes == {1: 10.0, 2: 12.5, 3: 13.0}


def test_empty_data_saves_nothing(db):
    assert DataFetcher(db, FakeCache()).save_to_database([]) == 0


def test_a_malformed_row_is_skipped_and_the_good_rows_are_kept(db):
    bad = {"symbol": "T.TO", "timestamp": "2026-12-05T05:00:00+00:00"}  # no prices
    saved = DataFetcher(db, FakeCache()).save_to_database([row(1, 10.0), bad, row(3, 12.0)])
    assert saved == 2
    assert sorted(q.timestamp.day for q in db.query(StockQuote)) == [1, 3]


def history(closes):
    ticker = MagicMock()
    ticker.history.return_value = pd.DataFrame(
        {"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": [1000] * len(closes)},
        index=pd.date_range("2026-12-01", periods=len(closes), tz="UTC"))
    return ticker


def test_a_cached_answer_skips_yahoo_and_use_cache_false_bypasses_it(db):
    cache = FakeCache()
    fetcher = DataFetcher(db, cache)
    with patch("app.services.data_fetcher.yf.Ticker", return_value=history([10.0, 11.0])) as ticker, \
         patch.object(DataFetcher, "_rate_limit"):
        first = fetcher.fetch_historical_yfinance("T.TO", period="5d")
        again = fetcher.fetch_historical_yfinance("T.TO", period="5d")
        fresh = fetcher.fetch_historical_yfinance("T.TO", period="5d", use_cache=False)
    assert first == again and len(first) == 2
    assert ticker.call_count == 2  # the repeat came from the cache; use_cache=False went to Yahoo


def test_an_empty_yahoo_answer_is_an_empty_list_and_is_not_cached(db):
    cache = FakeCache()
    empty = MagicMock()
    empty.history.return_value = pd.DataFrame()
    with patch("app.services.data_fetcher.yf.Ticker", return_value=empty), patch.object(DataFetcher, "_rate_limit"):
        assert DataFetcher(db, cache).fetch_historical_yfinance("ZZZ") == []
    assert cache.stored == {}


def test_duplicate_rows_in_one_batch_keep_the_last_and_count_once(db):
    saved = DataFetcher(db, FakeCache()).save_to_database([row(1, 10.0), row(1, 99.0), row(2, 11.0)])
    assert saved == 2
    assert {q.timestamp.day: q.close for q in db.query(StockQuote)} == {1: 99.0, 2: 11.0}


def test_a_big_batch_is_saved_in_chunks(db):
    fetcher = DataFetcher(db, FakeCache())
    start = datetime(2020, 1, 1, 5, tzinfo=timezone.utc)
    many = [{**row(1, float(i)), "timestamp": (start + timedelta(days=i)).isoformat()} for i in range(1300)]
    with patch.object(DataFetcher, "_SAVE_CHUNK", 400):  # 4 statements: 400 + 400 + 400 + 100
        assert fetcher.save_to_database(many) == 1300
    assert db.query(StockQuote).count() == 1300


def test_the_batch_is_one_statement_per_chunk_not_one_query_per_row(db):
    fetcher = DataFetcher(db, FakeCache())
    with patch.object(db, "execute", wraps=db.execute) as execute:
        fetcher.save_to_database([row(d, float(d)) for d in range(1, 29)])
    assert execute.call_count == 1


def test_a_database_error_saves_nothing_and_reports_zero(db):
    fetcher = DataFetcher(db, FakeCache())
    with patch.object(db, "execute", side_effect=RuntimeError("db down")):
        assert fetcher.save_to_database([row(1, 10.0)]) == 0
    assert db.query(StockQuote).count() == 0


def test_a_row_with_a_blank_value_is_dropped_and_the_rest_are_kept(db):
    ticker = history([10.0, 11.0, 12.0])
    frame = ticker.history.return_value
    frame["Volume"] = frame["Volume"].astype(float)
    frame.iloc[1, frame.columns.get_loc("Volume")] = float("nan")
    with patch("app.services.data_fetcher.yf.Ticker", return_value=ticker), patch.object(DataFetcher, "_rate_limit"):
        rows = DataFetcher(db, MagicMock()).fetch_historical_yfinance("T.TO", use_cache=False)
    assert [r["close"] for r in rows] == [10.0, 12.0]
