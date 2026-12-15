"""The quote endpoint returns what the UI reads: change, change_percent and the extra metrics."""
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import stocks

app = FastAPI()
app.include_router(stocks.router, prefix="/stocks")
client = TestClient(app)


def ticker(closes, info=None):
    t = MagicMock()
    t.info = info or {}
    t.history.return_value = pd.DataFrame(
        {"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": [100] * len(closes)},
        index=pd.date_range("2026-12-10", periods=len(closes)),
    ) if closes else pd.DataFrame()
    return t


@pytest.fixture(autouse=True)
def no_real_redis():
    with patch.object(stocks, "_redis", return_value=FakeRedis()):
        yield


def test_quote_has_change_since_previous_close_and_metrics():
    t = ticker([100.0, 110.0], {"longName": "Acme", "marketCap": 5, "trailingPE": 12.5, "dividendYield": 2.0, "trailingAnnualDividendYield": 0.02})
    with patch.object(stocks.yf, "Ticker", return_value=t):
        body = client.get("/stocks/quote/acme").json()
    assert body["price"] == 110.0
    assert body["change"] == 10.0
    assert round(body["change_percent"], 2) == 10.0
    assert (body["name"], body["market_cap"], body["pe_ratio"], body["dividend_yield"]) == ("Acme", 5, 12.5, 0.02)


def test_quote_has_the_dividend_dates_and_amount_as_calendar_days():
    info = {"exDividendDate": 1796947200, "dividendDate": 1798761600, "lastDividendValue": 0.188}
    with patch.object(stocks.yf, "Ticker", return_value=ticker([100.0, 110.0], info)):
        body = client.get("/stocks/quote/acme").json()
    assert (body["ex_dividend_date"], body["dividend_pay_date"], body["last_dividend"]) == ("2026-12-11", "2027-01-01", 0.188)


def test_a_stock_that_pays_no_dividend_has_no_dividend_fields():
    with patch.object(stocks.yf, "Ticker", return_value=ticker([100.0, 110.0], {"longName": "Acme"})):
        body = client.get("/stocks/quote/acme").json()
    assert (body["ex_dividend_date"], body["dividend_pay_date"], body["last_dividend"]) == (None, None, None)


def test_unknown_symbol_is_404_not_500():
    with patch.object(stocks.yf, "Ticker", return_value=ticker([])):
        assert client.get("/stocks/quote/nope").status_code == 404
        assert client.get("/stocks/history/nope").status_code == 404


def test_search_maps_yahoo_quotes():
    search = MagicMock(quotes=[
        {"symbol": "AAPL", "longname": "Apple Inc.", "exchDisp": "NASDAQ", "typeDisp": "Equity"},
        {"shortname": "no symbol"},
    ])
    with patch.object(stocks.yf, "Search", return_value=search):
        body = client.get("/stocks/search/apple").json()
    assert body == {"results": [{"symbol": "AAPL", "name": "Apple Inc.", "exchange": "NASDAQ", "type": "Equity"}]}


class FakeRedis:
    def __init__(self, broken=False):
        self.stored, self.broken = {}, broken

    def get(self, key):
        if self.broken:
            raise ConnectionError("redis down")
        return self.stored.get(key)

    def setex(self, key, ttl, value):
        if self.broken:
            raise ConnectionError("redis down")
        self.stored[key] = value


def test_a_quote_is_looked_up_once_per_cache_window():
    t = ticker([100.0, 110.0], {"longName": "Acme"})
    fake = FakeRedis()
    with patch.object(stocks.yf, "Ticker", return_value=t) as make, patch.object(stocks, "_redis", return_value=fake):
        first = client.get("/stocks/quote/acme").json()
        again = client.get("/stocks/quote/ACME").json()
    assert first == again and again["price"] == 110.0
    assert make.call_count == 1 and list(fake.stored) == ["stock_page_quote:ACME"]
    assert first["fetched_at"] == again["fetched_at"]  # the cached answer keeps the time it was fetched


def test_a_missing_symbol_is_not_cached():
    fake = FakeRedis()
    with patch.object(stocks.yf, "Ticker", return_value=ticker([])), patch.object(stocks, "_redis", return_value=fake):
        assert client.get("/stocks/quote/nope").status_code == 404
    assert fake.stored == {}


def test_a_quote_still_works_with_the_cache_down():
    t = ticker([100.0, 110.0], {"longName": "Acme"})
    with patch.object(stocks.yf, "Ticker", return_value=t), patch.object(stocks, "_redis", return_value=FakeRedis(broken=True)):
        assert client.get("/stocks/quote/acme").json()["price"] == 110.0


def test_history_rejects_a_period_or_interval_yahoo_does_not_know():
    with patch.object(stocks.yf, "Ticker") as make:
        assert client.get("/stocks/history/acme?period=forever").status_code == 400
        assert client.get("/stocks/history/acme?interval=2d").status_code == 400
    make.assert_not_called()
    with patch.object(stocks.yf, "Ticker", return_value=ticker([100.0, 101.0])):
        assert client.get("/stocks/history/acme?period=5d&interval=30m").status_code == 200


def test_history_and_quote_skip_a_blank_row():
    t = ticker([100.0, 110.0, float("nan")])
    with patch.object(stocks.yf, "Ticker", return_value=t):
        history = client.get("/stocks/history/acme")
        quote = client.get("/stocks/quote/acme")
    assert [r["close"] for r in history.json()["data"]] == [100.0, 110.0]
    assert quote.json()["price"] == 110.0
