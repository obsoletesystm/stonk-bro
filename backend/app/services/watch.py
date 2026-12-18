"""Penny stock watch list, phase 1: a nightly scan of low-priced stocks with unusual trading volume.

See docs/penny-stock-watch-spec-2026-12-18.md. The scan runs in a background task and keeps its result in
Redis; a request only reads it. It is a research queue, not a prediction.
"""
import json
import logging
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

import redis
import yfinance as yf
from yfinance import EquityQuery
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.data_fetcher import DataFetcher
from app.services import watch_news
from app.services.watch_scorecard import session_of

logger = logging.getLogger(__name__)

KEY = "watch:scan"
# Five days: the scan runs on weekdays, so this covers a weekend, a Monday holiday and one failed night,
# and a failed run still has a previous scan to keep.
TTL = 5 * 24 * 3600
KEEP = 60  # candidates kept, by relative volume
PAGE = 25  # rows Yahoo's screener returns a call
# shortcut: 100 pages is 2,500 stocks, well above the ~1,100 a $5 cap and 100,000 shares give today;
# raise it if the scan reports it hit the limit.
MAX_PAGES = 100
PAUSE = 0.5  # seconds between screener calls

# Risk flag thresholds, from the spec
THIN_SHARES = 250_000
THIN_DOLLARS = 25_000
MICRO_CAP = 50_000_000
SUB_PENNY = 0.10
RAN = 0.5


def _query() -> EquityQuery:
    exchanges = [e.strip() for e in settings.WATCH_EXCHANGES.split(",") if e.strip()]
    return EquityQuery("and", [
        EquityQuery("is-in", ["exchange", *exchanges]),
        EquityQuery("lt", ["intradayprice", settings.WATCH_MAX_PRICE]),
        EquityQuery("gt", ["avgdailyvol3m", settings.WATCH_MIN_VOLUME]),
    ])


def _row(q: dict) -> Optional[dict]:
    """One screener quote as a stored row, or None when it lacks what the ranking needs."""
    price, avg, today = q.get("regularMarketPrice"), q.get("averageDailyVolume3Month"), q.get("regularMarketVolume")
    if not q.get("symbol") or price is None or not avg or today is None:
        return None
    return {
        "symbol": q["symbol"],
        "name": q.get("longName") or q.get("shortName") or q.get("displayName"),
        "exchange": q.get("fullExchangeName"),
        "currency": q.get("currency"),
        "price": price,
        "market_cap": q.get("marketCap"),
        "avg_volume": avg,
        "rel_volume": round(today / avg, 2),
        "change_5d": None,
    }


def collect() -> List[dict]:
    """Every stock that passes the screener, paged. Raises on any screener error: a half scan is never kept."""
    query, rows = _query(), {}
    for page in range(MAX_PAGES):
        # Sorted by a number that changes only once a day. Sorted by today's volume the order shifts between
        # calls: on 1,132 stocks that gave 12 repeats and 12 never seen.
        result = yf.screen(query, count=PAGE, offset=page * PAGE, sortField="avgdailyvol3m", sortAsc=False)
        quotes = result.get("quotes") or []
        # still keep the first row of a repeated stock
        for r in filter(None, map(_row, quotes)):
            rows.setdefault(r["symbol"], r)
        if len(quotes) < PAGE or (page + 1) * PAGE >= (result.get("total") or 0):
            return list(rows.values())
        time.sleep(PAUSE)
    logger.warning(f"Watch scan stopped at {MAX_PAGES} pages")
    return list(rows.values())


def five_day_change(history: List[dict]) -> Optional[float]:
    """Change over the last five trading days, from the closes of one fetch.

    One fetch is one split-adjusted series, so a reverse split inside it does not read as a huge gain.
    """
    closes = [h["close"] for h in history if h.get("close")]
    if len(closes) < 2:
        return None
    base = closes[-6] if len(closes) >= 6 else closes[0]
    return round(closes[-1] / base - 1, 4)


def run_scan(db: Session, client: Optional[redis.Redis] = None) -> dict:
    """Scan, keep the top candidates by relative volume and store them. A screener error keeps the old scan."""
    client = client or redis.from_url(settings.REDIS_URL)
    try:
        rows = collect()
    except Exception as e:  # rate limit, changed endpoint, network: keep the previous scan
        logger.warning(f"Watch scan failed, keeping the previous one: {e}")
        return {"status": "failed", "error": str(e)[:200]}
    top = sorted(rows, key=lambda r: -r["rel_volume"])[:KEEP]
    fetcher = DataFetcher(db)
    for r in top:
        # a month, so five trading days are always in it; a failed fetch returns [] and leaves the change empty
        history = fetcher.fetch_historical_yfinance(r["symbol"], period="1mo", use_cache=False)
        r["change_5d"] = five_day_change(history)
        session = session_of(history)  # the trading day of these prices, which the scorecard keys on
        r["session"] = session.isoformat() if session else None
    scan = {
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        # the limits this scan used, so the page can show them instead of keeping its own copy
        "max_price": settings.WATCH_MAX_PRICE,
        "min_volume": settings.WATCH_MIN_VOLUME,
        "rows": top,
    }
    client.set(KEY, json.dumps(scan), ex=TTL)
    return {"status": "success", "screened": len(rows), "kept": len(top)}


def flags(row: dict, catalysts: List[str] = ()) -> List[str]:
    """Risk flags in plain words. They matter more than the ranking. The catalysts come from the news pass."""
    out = []
    price, avg = row["price"], row["avg_volume"]
    if avg < THIN_SHARES or avg * price < THIN_DOLLARS:
        out.append("Thin trading")
    if row["market_cap"] is not None and row["market_cap"] < MICRO_CAP:
        out.append("Micro cap")
    if price < SUB_PENNY:
        out.append("Sub-penny")
    if row["change_5d"] is not None and row["change_5d"] > RAN:
        out.append("Already ran")
    if "OTC" in (row["exchange"] or "").upper():
        out.append("Over-the-counter")
    if "financing" in catalysts:
        out.append("Financing news")  # a raise often means new shares and a falling price
    if "halt or resume" in catalysts:
        out.append("Halt news")  # a halt or a resume notice: the headline does not say which
    return out


def load(client: Optional[redis.Redis] = None) -> Optional[dict]:
    """The stored scan, or None when there is none or Redis cannot be read."""
    try:
        raw = (client or redis.from_url(settings.REDIS_URL)).get(KEY)
    except redis.RedisError as e:
        logger.warning(f"Could not read the watch scan: {e}")
        return None
    return json.loads(raw) if raw else None


def listing(
    max_price: Optional[float], min_volume: Optional[int], limit: int,
    client: Optional[redis.Redis] = None, articles: Optional[Dict[str, List[dict]]] = None,
) -> dict:
    """The stored scan narrowed by the page's fields, with flags and news.

    Stocks on the news come first: at least 2 distinct headlines and volume at least twice the usual, ordered by
    relative volume times the headline count, so a news burst with no trading ranks low. The rest follow by relative
    volume. A stock that already ran is flagged, not removed.

    A field left out (None) does not narrow. A field can only narrow: the scan already dropped anything above
    its own cap and below its own volume, and returns those limits so the page can show them.
    """
    scan = load(client)
    if not scan:
        return {"scanned_at": None, "max_price": None, "min_volume": None, "stocks": []}
    rows = [
        r for r in scan["rows"]
        if (max_price is None or r["price"] <= max_price) and (min_volume is None or r["avg_volume"] >= min_volume)
    ]
    stocks = []
    for r in rows:
        news = watch_news.summarize((articles or {}).get(r["symbol"], []))
        on_news = news["articles"] >= watch_news.MIN_ARTICLES and r["rel_volume"] >= watch_news.MIN_REL_VOLUME
        score = r["rel_volume"] * news["articles"] if on_news else r["rel_volume"]
        stocks.append((not on_news, -score, {**r, **news, "flags": flags(r, news["catalysts"])}))
    stocks.sort(key=lambda s: s[:2])
    return {
        "scanned_at": scan["scanned_at"],
        "max_price": scan.get("max_price"),
        "min_volume": scan.get("min_volume"),
        "stocks": [s[2] for s in stocks[:limit]],
    }
