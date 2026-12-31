"""Penny stock watch list, phase 3: the scorecard.

See docs/penny-stock-watch-spec-2026-12-18.md. Each scan saves its list; later every pick is measured 1, 5 and
20 trading days on. It exists to show whether the list is any good, so nothing may drop out of it: a stock with
no price counts as a loss of everything.
"""
import logging
import math
from datetime import date, timedelta
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.db import dialect_insert
from app.models.watch import WatchPick
from app.services import watch_news
from app.services.data_fetcher import DataFetcher

logger = logging.getLogger(__name__)

HORIZONS = (1, 5, 20)  # trading days
NO_QUOTE = "no_quote"
WORST = 3  # worst picks shown per horizon


def session_of(history: List[dict]) -> Optional[date]:
    """The trading day of the last close in a history fetch."""
    return date.fromisoformat(history[-1]["timestamp"][:10]) if history else None


def earliest_check(session: date, h: int) -> date:
    """The first day worth fetching prices for: h trading days is about h * 7/5 calendar days."""
    return session + timedelta(days=math.ceil(h * 7 / 5) - 1)


def deadline(session: date, h: int) -> date:
    """After this day a missing price counts as no quote. Four spare days cover holidays and failed nights."""
    return session + timedelta(days=math.ceil(h * 7 / 5) + 4)


def _session(r: dict, scan_day: date) -> date:
    return date.fromisoformat(r["session"]) if r.get("session") else scan_day  # no history: the scan's day


def record_picks(db: Session, rows: List[dict], scan_day: date) -> int:
    """Save a scan's list, one row per symbol per session date. A repeat (a market holiday) adds nothing."""
    added = 0
    for rank, r in enumerate(rows, start=1):
        session = _session(r, scan_day)
        stmt = dialect_insert(db)(WatchPick).values(
            symbol=r["symbol"], session_date=session, rank=rank, price=r["price"], currency=r.get("currency"),
            exchange=r.get("exchange"), name=r.get("name"), rel_volume=r.get("rel_volume"), outcomes={},
        ).on_conflict_do_nothing(index_elements=["symbol", "session_date"])
        added += db.execute(stmt).rowcount
    db.commit()
    return added


def record_news(db: Session, rows: List[dict], articles: Dict[str, List[dict]], scan_day: date) -> int:
    """Save the headline count and tags each listed stock had, as the page showed them. The news comes after the
    picks are saved, and only the first run of a session counts: a rerun later in the day must not rewrite it."""
    saved = 0
    for r in rows:
        pick = db.query(WatchPick).filter_by(symbol=r["symbol"], session_date=_session(r, scan_day)).one_or_none()
        if pick and pick.articles is None:
            news = watch_news.summarize(articles.get(r["symbol"], []))
            pick.articles, pick.catalysts = news["articles"], news["catalysts"]
            saved += 1
    db.commit()
    return saved


def measure(history: List[dict], session: date, h: int) -> Optional[float]:
    """Price change from the list date to h trading days on, from the closes of one fetch.

    One fetch is one split-adjusted series, so a reverse split in between does not read as a gain.
    None when the series has no row for the list date or none h days after it.
    """
    days = [x["timestamp"][:10] for x in history]
    if session.isoformat() not in days:
        return None
    i = days.index(session.isoformat())
    if i + h >= len(history) or not history[i]["close"]:
        return None
    return round(history[i + h]["close"] / history[i]["close"] - 1, 4)


def settle(db: Session, today: date, fetcher=None) -> dict:
    """Measure every pick whose horizons are due. One price fetch per symbol, however many picks it has.

    shortcut: a delisted stock and a failed fetch both return nothing, so a stock is marked no quote only after
    the deadline, by which time it has been tried on about four nights; use Yahoo's status if that ever misfires.
    """
    fetcher = fetcher or DataFetcher(db)
    due: Dict[str, list] = {}
    # Anything older than the longest deadline has settled
    for p in db.query(WatchPick).filter(WatchPick.session_date >= today - timedelta(days=60)):
        todo = [h for h in HORIZONS if str(h) not in p.outcomes and today >= earliest_check(p.session_date, h)]
        if todo:
            due.setdefault(p.symbol, []).append((p, todo))
    stats = {"symbols": len(due), "measured": 0, "no_quote": 0}
    for symbol, items in due.items():
        history = fetcher.fetch_historical_yfinance(symbol, period="3mo", use_cache=False)
        for p, todo in items:
            outcomes = dict(p.outcomes)
            for h in todo:
                change = measure(history, p.session_date, h)
                if change is not None:
                    outcomes[str(h)] = change
                    stats["measured"] += 1
                elif today > deadline(p.session_date, h):
                    outcomes[str(h)] = NO_QUOTE
                    stats["no_quote"] += 1
            p.outcomes = outcomes  # a new dict: SQLAlchemy does not see changes made inside a JSON value
        db.commit()
    return stats


def _totals(picks: List[WatchPick], h: int) -> dict:
    """The results of these picks at one horizon. A no-quote pick counts as -100% and as not up."""
    settled = [(p, p.outcomes[str(h)]) for p in picks if str(h) in p.outcomes]
    moves = [(p, -1.0 if v == NO_QUOTE else v) for p, v in settled]
    up = sum(1 for _, v in moves if v > 0)
    return {
        "settled": len(settled),
        "up": up,
        "no_quote": sum(1 for _, v in settled if v == NO_QUOTE),
        "share_up": up / len(settled) if settled else None,
        "average": sum(v for _, v in moves) / len(moves) if moves else None,
        "worst": [
            {"symbol": p.symbol, "session_date": p.session_date, "change": None if p.outcomes[str(h)] == NO_QUOTE else v}
            for p, v in sorted(moves, key=lambda pv: pv[1])[:WORST]
        ],
    }


def scorecard(db: Session) -> dict:
    """How the listed stocks moved, per horizon, and the same split by whether the list had news for them.

    Picks saved before the news was kept have no headline count and are in neither group.
    """
    # shortcut: reads every pick on each request, about 60 a weekday; aggregate in SQL past tens of thousands
    picks = db.query(WatchPick).all()
    on, off = [], []
    for p in picks:
        if p.articles is not None:
            (on if watch_news.on_news(p.articles, p.rel_volume or 0) else off).append(p)
    return {
        "picks": len(picks),
        "first_session": min((p.session_date for p in picks), default=None),
        "with_news_data": len(on) + len(off),
        "horizons": [
            {"days": h, **_totals(picks, h), "on_news": _totals(on, h), "no_news": _totals(off, h)}
            for h in HORIZONS
        ],
    }
