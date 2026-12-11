"""The quote endpoint returns what the UI reads: change, change_percent and the extra metrics."""
from unittest.mock import MagicMock, patch

import pandas as pd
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


def test_quote_has_change_since_previous_close_and_metrics():
    t = ticker([100.0, 110.0], {"longName": "Acme", "marketCap": 5, "trailingPE": 12.5, "dividendYield": 2.0, "trailingAnnualDividendYield": 0.02})
    with patch.object(stocks.yf, "Ticker", return_value=t):
        body = client.get("/stocks/quote/acme").json()
    assert body["price"] == 110.0
    assert body["change"] == 10.0
    assert round(body["change_percent"], 2) == 10.0
    assert (body["name"], body["market_cap"], body["pe_ratio"], body["dividend_yield"]) == ("Acme", 5, 12.5, 0.02)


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
