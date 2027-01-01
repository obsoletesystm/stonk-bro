"""Notifications: triggered alerts and news notices, and which of them have been seen"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.alert import Alert, AlertHistory
from app.models.news_notice import NewsNotice
from app.schemas.alert import Symbol
from app.services import news_notices, trending_digest
from app.services.trending import _naive_utc

router = APIRouter()
DIGEST_DAYS = 2  # the stored digest is rewritten as news arrives, so it only describes a recent notice


class ReadUpTo(BaseModel):
    up_to: int = 0  # the newest triggered alert the page showed
    news_up_to: int = 0  # and the newest news notice


class MuteStock(BaseModel):
    symbol: Symbol


@router.get("")
def list_notifications(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    """The newest of each kind, newest first, and how many of all of them are unread.

    The limit is for each kind, so the page always sees the newest of both and can mark them read.
    """
    rows = (
        db.query(AlertHistory, Alert)
        .join(Alert, Alert.id == AlertHistory.alert_id)
        .order_by(AlertHistory.id.desc())
        .limit(limit)
        .all()
    )
    found = [
        {
            "kind": "alert",
            "id": h.id,
            "symbol": a.symbol,
            # shortcut: the alert's current condition and threshold; copy them to the history row
            # if alerts ever become editable in the UI
            "condition": a.condition.value,
            "threshold": a.threshold_value,
            "price": h.price_at_trigger,
            "triggered_at": h.triggered_at,
            "read_at": h.read_at,
        }
        for h, a in rows
    ]
    notices = db.query(NewsNotice).order_by(NewsNotice.id.desc()).limit(limit).all()
    digests = trending_digest.read([n.symbol for n in notices])
    muted = news_notices.muted(db)
    fresh = datetime.utcnow() - timedelta(days=DIGEST_DAYS)
    found += [
        {
            "kind": "news",
            "id": n.id,
            "symbol": n.symbol,
            "message": n.message,
            "digest": digests.get(n.symbol, {}).get("text") if _naive_utc(n.created_at) >= fresh else None,
            "muted": n.symbol in muted,
            "triggered_at": n.created_at,
            "read_at": n.read_at,
        }
        for n in notices
    ]
    found.sort(key=lambda n: n["triggered_at"], reverse=True)
    unread = sum(
        db.query(func.count(model.id)).filter(model.read_at.is_(None)).scalar() for model in (AlertHistory, NewsNotice)
    )
    return {"unread_count": unread, "notifications": found}


@router.post("/read", status_code=204)
def mark_read(body: ReadUpTo, db: Session = Depends(get_db)):
    """Mark what has been seen. Anything newer than the page showed stays unread."""
    for model, up_to in ((AlertHistory, body.up_to), (NewsNotice, body.news_up_to)):
        db.query(model).filter(model.read_at.is_(None), model.id <= up_to).update(
            {model.read_at: func.now()}, synchronize_session=False
        )
    db.commit()


@router.post("/mute", status_code=204)
def mute_stock(body: MuteStock, db: Session = Depends(get_db)):
    """No more news notices for this stock for 90 days"""
    news_notices.mute(db, body.symbol)


@router.delete("/mute/{symbol}", status_code=204)
def unmute_stock(symbol: str, db: Session = Depends(get_db)):
    """News notices for this stock again"""
    news_notices.unmute(db, symbol)
