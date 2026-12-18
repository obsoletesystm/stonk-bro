"""Penny stock watch list endpoint"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.schemas.watch import Scorecard, WatchList
from app.services import watch, watch_news, watch_scorecard

router = APIRouter()


@router.get("", response_model=WatchList)
def get_watch(
    max_price: Optional[float] = Query(None, gt=0),
    min_volume: Optional[int] = Query(None, ge=0),
    limit: int = Query(25, ge=1, le=60),
    db: Session = Depends(get_db),
):
    """
    Low-priced stocks with unusual trading volume from the last nightly scan, with risk flags.
    The fields narrow the scan and are optional; they cannot widen it. The response gives the scan's own
    limits. Stocks with news about the company in the last 48 hours come first. A research queue, not a prediction.
    """
    return watch.listing(max_price, min_volume, limit, articles=watch_news.articles(db))


@router.get("/scorecard", response_model=Scorecard)
def get_scorecard(db: Session = Depends(get_db)):
    """How the stocks on past lists moved 1, 5 and 20 trading days later. A stock with no price counts as -100%."""
    return watch_scorecard.scorecard(db)
