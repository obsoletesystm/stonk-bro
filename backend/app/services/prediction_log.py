"""Log each day's prediction before the outcome is known, then measure it.

The test-set figures saved with a model say how it did on the past. This says how it did on days nobody had seen.
"""
import logging
import math
from datetime import date, timedelta
from typing import List, Optional

from sqlalchemy.orm import Session

from app.core.db import dialect_insert
from app.models.prediction import PredictionLog
from app.services.data_fetcher import DataFetcher
from app.services.watch_scorecard import measure

logger = logging.getLogger(__name__)


def record(db: Session, symbols: List[str], service, today: date) -> int:
    """Save today's prediction for each symbol that has a model. Returns how many were added.

    Only a prediction from today's close is saved: an older close may already have its answer known,
    and so may a model trained since.
    """
    added = 0
    for symbol in symbols:
        try:
            p = service.predict(db, symbol)
        except ValueError as e:  # no model, or no data
            logger.info(f"No prediction for {symbol}: {e}")
            continue
        except Exception:
            logger.exception(f"Prediction failed for {symbol}")
            db.rollback()  # a database error would otherwise fail every symbol after this one
            continue
        if p["session_date"] != today:
            logger.info(f"Latest close of {symbol} is {p['session_date']}, not today: not logged")
            continue
        stmt = dialect_insert(db)(PredictionLog).values(
            symbol=symbol, session_date=today, predicted=p["prediction"],
            beats_baseline=p["model_metadata"]["beats_baseline"],
        ).on_conflict_do_nothing(index_elements=["symbol", "session_date"])
        added += db.execute(stmt).rowcount
        db.commit()
    return added


def settle(db: Session, today: date, fetcher=None) -> int:
    """Fill in what the next close did. One price fetch per symbol: one split-adjusted series."""
    fetcher = fetcher or DataFetcher(db)
    waiting = db.query(PredictionLog).filter(
        PredictionLog.actual.is_(None),
        PredictionLog.session_date < today,
        PredictionLog.session_date >= today - timedelta(days=60),  # older ones will not get a price now
    ).all()
    measured = 0
    for symbol in {p.symbol for p in waiting}:
        history = fetcher.fetch_historical_yfinance(symbol, period="3mo", use_cache=False)
        # Today's row is only the price so far while the market is open, and a saved result is never redone
        history = [h for h in history if h["timestamp"][:10] < today.isoformat()]
        for p in (p for p in waiting if p.symbol == symbol):
            change = measure(history, p.session_date, 1)
            if change is not None:
                p.actual = change
                measured += 1
        db.commit()
    return measured


def scorecard(db: Session, symbol: Optional[str] = None) -> dict:
    """Measured predictions against the two easy guesses: "no change" and "always up"."""
    # shortcut: reads every row, about 250 per held stock a year; aggregate in SQL past tens of thousands
    query = db.query(PredictionLog)
    if symbol:
        query = query.filter(PredictionLog.symbol == symbol.upper())
    rows = query.all()
    done = [r for r in rows if r.actual is not None]
    n = len(done)

    def rmse(errors: List[float]) -> Optional[float]:
        return math.sqrt(sum(e * e for e in errors) / n) if n else None

    return {
        "logged": len(rows),
        "measured": n,
        # a flat day is neither up nor down, so it counts against both
        "direction_right": sum(1 for r in done if r.predicted * r.actual > 0) / n if n else None,
        "always_up_right": sum(1 for r in done if r.actual > 0) / n if n else None,
        "rmse": rmse([r.predicted - r.actual for r in done]),
        "no_change_rmse": rmse([r.actual for r in done]),
    }
