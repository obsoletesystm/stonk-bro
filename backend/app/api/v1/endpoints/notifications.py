"""Notifications: the triggered alerts, and which of them have been seen"""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.alert import Alert, AlertHistory

router = APIRouter()


class ReadUpTo(BaseModel):
    up_to: int  # the newest id the page showed


@router.get("")
def list_notifications(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    """The newest triggered alerts, and how many of all of them are unread"""
    rows = (
        db.query(AlertHistory, Alert)
        .join(Alert, Alert.id == AlertHistory.alert_id)
        .order_by(AlertHistory.id.desc())
        .limit(limit)
        .all()
    )
    return {
        "unread_count": db.query(func.count(AlertHistory.id)).filter(AlertHistory.read_at.is_(None)).scalar(),
        "notifications": [
            {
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
        ],
    }


@router.post("/read", status_code=204)
def mark_read(body: ReadUpTo, db: Session = Depends(get_db)):
    """Mark what has been seen. Anything newer than the page showed stays unread."""
    db.query(AlertHistory).filter(AlertHistory.read_at.is_(None), AlertHistory.id <= body.up_to).update(
        {AlertHistory.read_at: func.now()}, synchronize_session=False
    )
    db.commit()
