"""Tell the user when a stock they do not hold starts trending in the news.

Only stocks the news matcher knows can trend. docs/unheld-stock-alerts-spec-2026-12-31.md
"""
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models.alert import Alert, AlertCondition, AlertStatus
from app.models.news_notice import NewsNotice
from app.models.portfolio import PortfolioHolding
from app.models.recommendation import DismissedRecommendation
from app.services import trending

WINDOW_HOURS = 48
PER_DAY = 3
AGAIN_AFTER_DAYS = 7
MUTE_DAYS = 90
MUTED = "NEWS_NOTICE"  # how a mute is filed among the dismissed suggestions


def muted(db: Session) -> set:
    since = datetime.utcnow() - timedelta(days=MUTE_DAYS)
    return {d.symbol for d in db.query(DismissedRecommendation).filter(
        DismissedRecommendation.condition == MUTED, DismissedRecommendation.dismissed_at >= since)}


def mute(db: Session, symbol: str) -> None:
    db.merge(DismissedRecommendation(symbol=symbol.upper(), condition=MUTED, dismissed_at=datetime.utcnow()))
    db.commit()


def unmute(db: Session, symbol: str) -> None:
    db.query(DismissedRecommendation).filter(
        DismissedRecommendation.symbol == symbol.upper(), DismissedRecommendation.condition == MUTED
    ).delete()
    db.commit()


def _message(row: dict) -> str:
    usual = "under 1" if row["usual"] < 1 else f"{row['usual']:g}"
    turning = f" {row['label']}." if row["label"].startswith("Turning") else ""
    return f"{row['symbol']} is in the news: {row['recent']} articles in 2 days, usually {usual}.{turning}"


def raise_notices(db: Session) -> int:
    """Record a notice for each newly trending stock you do not hold, strongest first. Returns how many."""
    now = datetime.utcnow()
    room = PER_DAY - db.query(NewsNotice).filter(NewsNotice.created_at >= now - timedelta(days=1)).count()
    if room <= 0:
        return 0

    skip = muted(db)
    skip |= {s.upper() for (s,) in db.query(PortfolioHolding.symbol).filter(PortfolioHolding.shares > 0)}
    # its own news alert already reports it
    skip |= {s.upper() for (s,) in db.query(Alert.symbol).filter(
        Alert.condition == AlertCondition.NEWS_VOLUME_SPIKE, Alert.status == AlertStatus.ACTIVE)}
    skip |= {s for (s,) in db.query(NewsNotice.symbol).filter(
        NewsNotice.created_at >= now - timedelta(days=AGAIN_AFTER_DAYS))}

    new = [r for r in trending.get_trending(db, WINDOW_HOURS, limit=100) if r["symbol"] not in skip][:room]
    db.add_all(NewsNotice(symbol=r["symbol"], message=_message(r)) for r in new)
    db.commit()
    return len(new)
