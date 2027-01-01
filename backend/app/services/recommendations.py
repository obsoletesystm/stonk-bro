"""Alerts worth setting for the stocks you hold.

Every suggestion is one of the alert types that already exist, and "already true" is judged by the
code that checks alerts. The numbers are a first guess: docs/recommended-alerts-spec-2026-12-31.md
"""
import statistics
from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy.orm import Session

from app.models.alert import Alert, AlertCondition as C, AlertStatus
from app.models.news import SentimentHistory
from app.models.portfolio import PortfolioHolding
from app.models.recommendation import DismissedRecommendation
from app.models.stock import StockQuote
from app.services.alert_service import AlertService
from app.services.news_alert_service import NEWS_WINDOW_DAYS, NewsAlertService
from app.services.news_service import NewsService

UNDER_COST = 0.90
MOVE_DEVIATIONS, MOVE_FLOOR = 2.5, 3.0  # daily change, percent
MAD_TO_DEVIATION = 1.4826  # scales a median absolute deviation to a standard deviation on ordinary days
VOLUME_TIMES = 3
SPIKE_TIMES = 3.0
SPIKE_MIN_DAILY = 1.0  # quieter than this and two articles in a day would count as a spike
BAD_NEWS, BAD_NEWS_ARTICLES = -0.3, 5
RECENT_DAYS = 60
YEAR_ROWS = 200  # fewer trading days than this cannot be called a year
STALE_DAYS = 7  # a long weekend is 4
TRIGGERED_HIDES_DAYS, DISMISSED_HIDES_DAYS = 14, 90


def _round(price: float) -> float:
    return round(price, 2 if price >= 1 else 3)


def _price_rules(db: Session, symbol: str, cost: float):
    """(condition, threshold, reason) for the rules that read prices, less those true right now"""
    now = datetime.now()
    rows = (
        db.query(StockQuote.timestamp, StockQuote.close, StockQuote.volume)
        .filter(StockQuote.symbol == symbol, StockQuote.timestamp >= now - timedelta(days=365))
        .order_by(StockQuote.timestamp)
        .all()
    )
    if not rows or rows[-1].timestamp.date() < (now - timedelta(days=STALE_DAYS)).date():
        return []
    closes = [r.close for r in rows]
    latest = closes[-1]

    rules = [(C.PRICE_BELOW, _round(cost * UNDER_COST), "10% under what you paid")]
    # not while the stock sits on that low or high already
    if len(rows) >= YEAR_ROWS and latest > min(closes):
        rules.append((C.PRICE_BELOW, _round(min(closes)), "Lowest price in a year"))
    if len(rows) >= YEAR_ROWS and latest < max(closes):
        rules.append((C.PRICE_ABOVE, _round(max(closes)), "Highest price in a year"))
    if len(rows) > RECENT_DAYS:
        recent = closes[-RECENT_DAYS - 1:]
        changes = [(b - a) / a * 100 for a, b in zip(recent, recent[1:]) if a]
        # the median ignores a few huge days, which would push the threshold out of reach
        middle = statistics.median(changes)
        typical = MAD_TO_DEVIATION * statistics.median(abs(c - middle) for c in changes)
        move = max(MOVE_FLOOR, round(MOVE_DEVIATIONS * typical, 1))
        rules.append((C.PRICE_CHANGE_PERCENT, move, "Bigger than this stock's usual day"))
        median = statistics.median(r.volume for r in rows[-RECENT_DAYS:])
        if median > 0:
            rules.append((C.VOLUME_ABOVE, float(round(VOLUME_TIMES * median)), "Three times the usual trading"))

    previous = closes[-2] if len(closes) > 1 else None
    return [
        rule for rule in rules
        if not AlertService.check_alert_condition(
            SimpleNamespace(condition=rule[0], threshold_value=rule[1]), latest, previous, rows[-1].volume)
    ]


def _news_rules(db: Session, symbol: str):
    rules = []

    def true_now(condition, threshold, sentiment=0.0):
        alert = SimpleNamespace(condition=condition, threshold_value=threshold, symbol=symbol)
        return NewsAlertService.check_sentiment_condition(db, alert, sentiment)

    window_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=NEWS_WINDOW_DAYS)
    history = db.query(SentimentHistory.total_articles).filter(
        SentimentHistory.symbol == symbol,
        SentimentHistory.date >= window_start - timedelta(days=7),
        SentimentHistory.date < window_start,
        SentimentHistory.total_articles.isnot(None),
    ).all()
    # the spike check needs three days to know what is usual; a quiet day has no row
    usual = sum(h.total_articles for h in history) / 7
    if len(history) >= 3 and usual >= SPIKE_MIN_DAILY and not true_now(C.NEWS_VOLUME_SPIKE, SPIKE_TIMES):
        rules.append((C.NEWS_VOLUME_SPIKE, SPIKE_TIMES, "Much more news than usual"))

    if NewsService.get_sentiment_summary(db, symbol, days=7)["total_articles"] >= BAD_NEWS_ARTICLES:
        tone = NewsService.get_sentiment_summary(db, symbol, days=NEWS_WINDOW_DAYS)["avg_sentiment"]
        if not true_now(C.SENTIMENT_BELOW, BAD_NEWS, tone):
            rules.append((C.SENTIMENT_BELOW, BAD_NEWS, "The news has turned negative"))
    return rules


def _hidden(db: Session) -> set:
    now = datetime.now()
    hidden = set()
    for alert in db.query(Alert).all():
        recently_fired = (alert.status == AlertStatus.TRIGGERED and alert.triggered_at is not None
                          and alert.triggered_at.date() >= (now - timedelta(days=TRIGGERED_HIDES_DAYS)).date())
        if alert.status != AlertStatus.TRIGGERED or recently_fired:
            hidden.add((alert.symbol.upper(), alert.condition.value))
    dismissed = db.query(DismissedRecommendation).filter(
        DismissedRecommendation.dismissed_at >= now - timedelta(days=DISMISSED_HIDES_DAYS))
    hidden.update((d.symbol, d.condition) for d in dismissed)
    return hidden


def recommend(db: Session) -> list:
    """One suggestion at most per held stock and alert type"""
    positions: dict = {}  # symbol -> (shares, cost), across portfolios
    for h in db.query(PortfolioHolding).filter(PortfolioHolding.shares > 0):
        shares, cost = positions.get(h.symbol.upper(), (0, 0))
        positions[h.symbol.upper()] = (shares + h.shares, cost + h.shares * h.average_cost)

    hidden = _hidden(db)
    found = []
    for symbol, (shares, cost) in sorted(positions.items()):
        best: dict = {}
        for condition, threshold, reason in _price_rules(db, symbol, cost / shares) + _news_rules(db, symbol):
            if (symbol, condition.value) in hidden:
                continue
            # two "price below" rules: the higher one is nearer the price, so it fires first
            if condition not in best or threshold > best[condition]["threshold"]:
                best[condition] = {"symbol": symbol, "condition": condition, "threshold": threshold, "reason": reason}
        found.extend(best.values())
    return found


def dismiss(db: Session, symbol: str, condition: C) -> None:
    db.merge(DismissedRecommendation(symbol=symbol.upper(), condition=condition.value, dismissed_at=datetime.now()))
    db.commit()
