"""Penny stock watch list responses"""
from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel


class WatchArticle(BaseModel):
    title: str
    url: Optional[str] = None
    published_at: Optional[datetime] = None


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
    articles: int = 0  # distinct headlines in the last 48 hours that name the company
    catalysts: List[str] = []
    latest: List[WatchArticle] = []  # the two newest
    flags: List[str]


class WatchList(BaseModel):
    scanned_at: Optional[datetime] = None  # None when no scan has run
    max_price: Optional[float] = None  # the limits the scan itself used
    min_volume: Optional[int] = None
    stocks: List[WatchStock]


class ScorecardWorst(BaseModel):
    symbol: str
    session_date: date
    change: Optional[float] = None  # None: no quote, counted as -100%


class ScorecardTotals(BaseModel):
    settled: int  # picks measured at this horizon, no-quote ones included
    up: int
    no_quote: int
    share_up: Optional[float] = None
    average: Optional[float] = None  # a no-quote pick counts as -1
    worst: List[ScorecardWorst]


class ScorecardHorizon(ScorecardTotals):
    days: int  # trading days after the list date
    on_news: ScorecardTotals  # picks that had at least 2 headlines and twice the usual volume when listed
    no_news: ScorecardTotals  # the other picks that have news data


class Scorecard(BaseModel):
    picks: int
    first_session: Optional[date] = None
    with_news_data: int = 0  # picks saved since the news was kept; only these can be split
    horizons: List[ScorecardHorizon]
