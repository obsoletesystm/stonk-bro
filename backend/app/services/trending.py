"""Trending stocks: the ones with more news in a recent window than their usual rate."""
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.alert import Alert
from app.models.news import NewsArticle
from app.models.portfolio import PortfolioHolding
from app.models.sentiment import CompanyAlias, Stock

BASELINE_DAYS = 14
MIN_RECENT = 3  # distinct articles in the window
MIN_RATIO = 2.0  # times the usual rate
MIN_MATCH_DAYS = 7  # a stock matched for less than this has no usual rate yet: its first articles are not a trend
MIN_BASELINE_SCORED = 3
SHIFT = 0.3  # change in average sentiment that counts as turning
MAX_ARTICLES = 5


def _naive_utc(when: datetime) -> datetime:
    return when.astimezone(timezone.utc).replace(tzinfo=None) if when.tzinfo else when


def _key(title: str) -> str:
    """One story often arrives from several feeds with the same title: count it once."""
    return re.sub(r'\W+', ' ', title.lower()).strip()


def matched_since(db: Session) -> Dict[str, datetime]:
    """When each symbol began to be matched in news: its earliest holding, alert or approved alias."""
    since: Dict[str, datetime] = {}

    def note(symbol: str, when: Optional[datetime]) -> None:
        if when is not None:
            when = _naive_utc(when)
            since[symbol] = min(when, since.get(symbol, when))

    for h in db.query(PortfolioHolding.symbol, PortfolioHolding.created_at):
        note(h.symbol, h.created_at)
    for a in db.query(Alert.symbol, Alert.created_at):
        note(a.symbol, a.created_at)
    for a in db.query(CompanyAlias).filter(CompanyAlias.status == 'approved'):
        note(a.symbol, a.reviewed_at or a.created_at)
    return since


def _mean(values: List[float]) -> Optional[float]:
    return sum(values) / len(values) if values else None


def _label(average: Optional[float], change: Optional[float]) -> str:
    if change is not None:
        return "Turning positive" if change >= SHIFT else "Turning negative" if change <= -SHIFT else "Steady"
    if average is None:
        return "Not scored"
    return "Positive" if average >= SHIFT else "Negative" if average <= -SHIFT else "Mixed"


def get_trending(db: Session, window_hours: int = 48, limit: int = 10, now: Optional[datetime] = None) -> List[dict]:
    now = now or datetime.utcnow()
    window_start = now - timedelta(hours=window_hours)
    baseline_start = window_start - timedelta(days=BASELINE_DAYS)

    recent: Dict[str, Dict[str, NewsArticle]] = {}
    baseline: Dict[str, Dict[str, NewsArticle]] = {}
    first_seen: Dict[str, datetime] = {}
    for a in db.query(NewsArticle).filter(NewsArticle.published_at >= baseline_start).order_by(NewsArticle.published_at.desc()):
        for symbol in a.symbols or []:
            bucket = recent if a.published_at >= window_start else baseline
            bucket.setdefault(symbol, {}).setdefault(_key(a.title), a)
            first_seen[symbol] = min(a.published_at, first_seen.get(symbol, a.published_at))

    since = matched_since(db)
    scale = window_hours / (BASELINE_DAYS * 24)
    names = {s.symbol: s.company_name for s in db.query(Stock.symbol, Stock.company_name)}
    ranked = []
    for symbol, now_articles in recent.items():
        count = len(now_articles)
        usual = len(baseline.get(symbol, {})) * scale
        ratio = count / max(usual, 1)
        if count < MIN_RECENT or ratio < MIN_RATIO:
            continue
        if since.get(symbol, first_seen[symbol]) > now - timedelta(days=MIN_MATCH_DAYS):
            continue
        scores = [a.sentiment_score for a in now_articles.values() if a.sentiment_score is not None]
        old_scores = [a.sentiment_score for a in baseline.get(symbol, {}).values() if a.sentiment_score is not None]
        average = _mean(scores)
        change = average - _mean(old_scores) if average is not None and len(old_scores) >= MIN_BASELINE_SCORED else None
        ranked.append({
            "symbol": symbol,
            "name": names.get(symbol),
            "recent": count,
            "usual": round(usual, 1),
            "ratio": round(ratio, 1),
            "avg_sentiment": None if average is None else round(average, 2),
            "sentiment_change": None if change is None else round(change, 2),
            "label": _label(average, change),
            "articles": [
                {"title": a.title, "url": a.url, "source": a.source, "published_at": a.published_at}
                for a in list(now_articles.values())[:MAX_ARTICLES]
            ],
            "_score": count * min(ratio, 5),
        })
    ranked.sort(key=lambda r: (-r["_score"], -abs(r["sentiment_change"] or 0)))
    return [{k: v for k, v in r.items() if k != "_score"} for r in ranked[:limit]]
