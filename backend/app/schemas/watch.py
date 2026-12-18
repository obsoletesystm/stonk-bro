"""Penny stock watch list responses"""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class WatchStock(BaseModel):
    symbol: str
    name: Optional[str] = None
    exchange: Optional[str] = None
    currency: Optional[str] = None
    price: float
    market_cap: Optional[float] = None
    avg_volume: float
    rel_volume: float  # today's volume over the 3-month average
    change_5d: Optional[float] = None  # a fraction; empty when Yahoo gave no prices
    flags: List[str]


class WatchList(BaseModel):
    scanned_at: Optional[datetime] = None  # None when no scan has run
    max_price: Optional[float] = None  # the limits the scan itself used
    min_volume: Optional[int] = None
    stocks: List[WatchStock]
