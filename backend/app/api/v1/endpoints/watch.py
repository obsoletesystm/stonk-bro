"""Penny stock watch list endpoint"""
from typing import Optional

from fastapi import APIRouter, Query

from app.schemas.watch import WatchList
from app.services import watch

router = APIRouter()


@router.get("", response_model=WatchList)
def get_watch(
    max_price: Optional[float] = Query(None, gt=0),
    min_volume: Optional[int] = Query(None, ge=0),
    limit: int = Query(25, ge=1, le=60),
):
    """
    Low-priced stocks with unusual trading volume from the last nightly scan, with risk flags.
    The fields narrow the scan and are optional; they cannot widen it. The response gives the scan's own
    limits. A research queue, not a prediction.
    """
    return watch.listing(max_price, min_volume, limit)
