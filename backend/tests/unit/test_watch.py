"""Penny stock watch list, phase 1: the scan, the flags and the listing."""
import json

import pytest
import redis
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import watch as watch_endpoint
from app.services import watch


class FakeRedis:
    def __init__(self):
        self.data, self.ttl = {}, {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self.data[key], self.ttl[key] = value, ex


def quote(symbol, price=1.0, avg=500_000, today=1_000_000, **extra):
    return {"symbol": symbol, "longName": symbol + " Corp", "fullExchangeName": "TSXV", "currency": "CAD",
            "regularMarketPrice": price, "averageDailyVolume3Month": avg, "regularMarketVolume": today,
            "marketCap": 80_000_000, **extra}


def screener(pages, calls=None):
    """A yf.screen that serves these pages of quotes in order."""
    total = sum(len(p) for p in pages)

    def screen(query, count, offset, sortField, sortAsc):
        assert sortField == "avgdailyvol3m"  # today's volume shifts between calls and repeats or loses stocks
        if calls is not None:
            calls.append(offset)
        return {"quotes": pages[offset // watch.PAGE], "total": total}
    return screen


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(watch.time, "sleep", lambda s: None)


def test_collect_pages_through_every_survivor_and_skips_rows_it_cannot_rank(monkeypatch):
    calls = []
    page1 = [quote(f"A{i}") for i in range(25)]
    page2 = [quote("B1"), quote("NOVOL", today=None), quote("NOAVG", avg=0), {"symbol": "NOPRICE"}]
    monkeypatch.setattr(watch.yf, "screen", screener([page1, page2], calls))
    rows = watch.collect()
    assert calls == [0, 25]  # stopped after the short page
    assert len(rows) == 26 and rows[-1]["symbol"] == "B1"
    assert rows[0] == {"symbol": "A0", "name": "A0 Corp", "exchange": "TSXV", "currency": "CAD", "price": 1.0,
                       "market_cap": 80_000_000, "avg_volume": 500_000, "rel_volume": 2.0, "change_5d": None}


def test_a_stock_repeated_across_pages_counts_once(monkeypatch):
    page1 = [quote(f"A{i}") for i in range(24)] + [quote("DUP", today=2_000_000)]
    page2 = [quote("DUP", today=9_000_000), quote("B1")]  # Yahoo repeated DUP, with a later volume
    monkeypatch.setattr(watch.yf, "screen", screener([page1, page2]))
    rows = watch.collect()
    assert [r["symbol"] for r in rows].count("DUP") == 1 and len(rows) == 26
    assert next(r for r in rows if r["symbol"] == "DUP")["rel_volume"] == 4.0  # the first row


def test_the_query_uses_the_scan_settings(monkeypatch):
    monkeypatch.setattr(watch.settings, "WATCH_MAX_PRICE", 3.0)
    monkeypatch.setattr(watch.settings, "WATCH_MIN_VOLUME", 200_000)
    monkeypatch.setattr(watch.settings, "WATCH_EXCHANGES", "TOR, VAN")
    text = json.dumps(watch._query().to_dict())
    assert '"TOR"' in text and '"VAN"' in text and '"CNQ"' not in text and "3.0" in text and "200000" in text


def test_five_day_change_uses_the_last_six_closes_of_one_fetch():
    closes = lambda *c: [{"close": x} for x in c]
    assert watch.five_day_change(closes(1, 2, 3, 4, 5, 6, 7, 8)) == pytest.approx(8 / 3 - 1, abs=1e-4)  # 6th from last
    assert watch.five_day_change(closes(2, 3, 4)) == 1.0  # fewer than six closes: from the first
    assert watch.five_day_change(closes(5)) is None
    assert watch.five_day_change([]) is None


class History:
    """DataFetcher stand-in: closes by symbol, nothing for a symbol Yahoo gave nothing for."""
    def __init__(self, db):
        pass

    def fetch_historical_yfinance(self, symbol, period, use_cache):
        assert period == "1mo" and use_cache is False
        if symbol == "EMPTY":
            return []
        return [{"timestamp": "2026-12-17T00:00:00-05:00", "close": 1.0}, {"timestamp": "2026-12-18T00:00:00-05:00", "close": 1.5}]


def test_the_scan_keeps_the_top_candidates_by_relative_volume_and_stores_them(monkeypatch):
    rows = [quote("LOW", today=600_000), quote("TOP", today=3_000_000), quote("EMPTY", today=2_000_000), quote("MID", today=1_000_000)]
    monkeypatch.setattr(watch.yf, "screen", screener([rows]))
    monkeypatch.setattr(watch, "KEEP", 3)
    monkeypatch.setattr(watch, "DataFetcher", History)
    fake = FakeRedis()
    assert watch.run_scan(None, fake) == {"status": "success", "screened": 4, "kept": 3}
    stored = json.loads(fake.data[watch.KEY])
    assert [r["symbol"] for r in stored["rows"]] == ["TOP", "EMPTY", "MID"]  # LOW dropped
    assert stored["rows"][0]["change_5d"] == 0.5 and stored["rows"][0]["session"] == "2026-12-18"
    assert stored["rows"][1]["session"] is None  # no prices, no session
    assert stored["rows"][1]["change_5d"] is None  # kept, with no change
    assert fake.ttl[watch.KEY] == 5 * 24 * 3600 and stored["scanned_at"]
    assert (stored["max_price"], stored["min_volume"]) == (watch.settings.WATCH_MAX_PRICE, watch.settings.WATCH_MIN_VOLUME)


def test_a_screener_error_keeps_the_previous_scan(monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("Too Many Requests")
    monkeypatch.setattr(watch.yf, "screen", broken)
    fake = FakeRedis()
    fake.data[watch.KEY] = '{"scanned_at": "old", "rows": []}'
    result = watch.run_scan(None, fake)
    assert result["status"] == "failed" and "Too Many Requests" in result["error"]
    assert fake.data[watch.KEY] == '{"scanned_at": "old", "rows": []}'


def test_a_screener_that_fails_on_a_later_page_stores_nothing(monkeypatch):
    def screen(query, count, offset, sortField, sortAsc):
        if offset:
            raise RuntimeError("Too Many Requests")
        return {"quotes": [quote(f"A{i}") for i in range(25)], "total": 99}
    monkeypatch.setattr(watch.yf, "screen", screen)
    fake = FakeRedis()
    assert watch.run_scan(None, fake)["status"] == "failed"
    assert fake.data == {}  # a half scan would give the wrong top 60


def row(**kw):
    return {"symbol": "X", "price": 1.0, "avg_volume": 500_000, "market_cap": 80_000_000, "change_5d": 0.0, "exchange": "TSXV", **kw}


def test_each_flag_appears_at_its_threshold_and_not_below_it():
    assert watch.flags(row()) == []
    assert watch.flags(row(avg_volume=249_999)) == ["Thin trading"]
    assert watch.flags(row(avg_volume=250_000)) == []
    assert watch.flags(row(price=0.09, avg_volume=250_000)) == ["Thin trading", "Sub-penny"]  # $22,500 a day
    assert watch.flags(row(market_cap=49_999_999)) == ["Micro cap"]
    assert watch.flags(row(market_cap=None)) == []
    assert watch.flags(row(price=0.099)) == ["Sub-penny"]  # $49,500 a day is not thin
    assert watch.flags(row(price=0.10)) == []
    assert watch.flags(row(change_5d=0.51)) == ["Already ran"]
    assert watch.flags(row(change_5d=0.5)) == []
    assert watch.flags(row(exchange="OTC Markets OTCPK")) == ["Over-the-counter"]


def test_the_listing_only_narrows_the_scan_and_sorts_by_relative_volume():
    fake = FakeRedis()
    fake.data[watch.KEY] = json.dumps({"scanned_at": "2026-12-18T21:40:00+00:00", "max_price": 5.0, "min_volume": 100_000, "rows": [
        row(symbol="A", price=1.0, rel_volume=2.0), row(symbol="B", price=4.0, rel_volume=5.0),
        row(symbol="C", price=2.0, rel_volume=3.0, avg_volume=150_000), row(symbol="D", price=3.0, rel_volume=1.0),
    ]})
    out = watch.listing(5.0, 100_000, 25, fake)
    assert [s["symbol"] for s in out["stocks"]] == ["B", "C", "A", "D"] and out["scanned_at"].startswith("2026-12-18")
    assert [s["symbol"] for s in watch.listing(2.5, 100_000, 25, fake)["stocks"]] == ["C", "A"]  # narrower price
    assert [s["symbol"] for s in watch.listing(5.0, 200_000, 25, fake)["stocks"]] == ["B", "A", "D"]  # narrower volume
    assert len(watch.listing(5.0, 100_000, 2, fake)["stocks"]) == 2
    assert len(watch.listing(50.0, 0, 25, fake)["stocks"]) == 4  # wider fields add nothing: the scan kept four
    both = watch.listing(None, None, 25, fake)  # no fields: the scan as it is, with its own limits
    assert len(both["stocks"]) == 4 and (both["max_price"], both["min_volume"]) == (5.0, 100_000)


def test_no_scan_or_a_dead_redis_gives_an_empty_list():
    class Broken:
        def get(self, key):
            raise redis.ConnectionError("down")
    empty = {"scanned_at": None, "max_price": None, "min_volume": None, "stocks": []}
    assert watch.listing(5, 0, 25, FakeRedis()) == empty
    assert watch.listing(5, 0, 25, Broken()) == empty


def test_the_endpoint_sends_no_limit_unless_asked(monkeypatch):
    seen = {}
    monkeypatch.setattr(watch, "listing", lambda max_price, min_volume, limit, articles: seen.update(a=(max_price, min_volume, limit)) or {"stocks": []})
    monkeypatch.setattr(watch_endpoint.watch_news, "articles", lambda db: {})
    app = FastAPI()
    app.include_router(watch_endpoint.router, prefix="/watch")
    client = TestClient(app)
    assert client.get("/watch").json() == {"scanned_at": None, "max_price": None, "min_volume": None, "stocks": []}
    assert seen["a"] == (None, None, 25)  # the scan's own limits apply
    client.get("/watch?max_price=2&min_volume=300000")
    assert seen["a"] == (2.0, 300_000, 25)
    assert client.get("/watch?max_price=0").status_code == 422 and client.get("/watch?limit=61").status_code == 422
