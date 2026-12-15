"""Stock data endpoints"""
import json
import logging
from fastapi import APIRouter, HTTPException
from typing import List, Optional
import redis
import yfinance as yf
from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.services.data_fetcher import complete_rows

logger = logging.getLogger(__name__)

router = APIRouter()

# What Yahoo accepts. Anything else is a 400 here, not a 500 with Yahoo's error text.
PERIODS = {"1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "ytd", "max"}
INTERVALS = {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h", "1d", "5d", "1wk", "1mo", "3mo"}


def _day(epoch):
    """Yahoo gives dividend dates as epoch seconds at midnight UTC: the calendar day, as YYYY-MM-DD."""
    return datetime.fromtimestamp(epoch, timezone.utc).date().isoformat() if epoch else None


def _redis():
    return redis.from_url(settings.REDIS_URL)


@router.get("/quote/{symbol}")
def get_stock_quote(symbol: str):
    """
    Get current quote for a stock symbol

    Example: /api/v1/stocks/quote/AAPL
    """
    key = f"stock_page_quote:{symbol.upper()}"
    try:
        cached = _redis().get(key)
        if cached:
            return json.loads(cached)
    except Exception as e:
        logger.warning(f"Quote cache error: {e}")

    try:
        ticker = yf.Ticker(symbol.upper())
        info = ticker.info  # slow: several Yahoo requests, which is why the answer is cached below

        # Two days, so the change since the previous close can be worked out
        hist = complete_rows(ticker.history(period="2d"))
        if hist.empty:
            raise HTTPException(status_code=404, detail=f"No data found for symbol {symbol}")

        latest = hist.iloc[-1]
        price = float(latest["Close"])
        prev_close = float(hist["Close"].iloc[-2]) if len(hist) > 1 else info.get("previousClose") or price
        change = price - prev_close

        quote = {
            "symbol": symbol.upper(),
            "name": info.get("longName", symbol),
            "price": price,
            "change": change,
            "change_percent": (change / prev_close * 100) if prev_close else 0.0,
            "open": float(latest["Open"]),
            "high": float(latest["High"]),
            "low": float(latest["Low"]),
            "volume": int(latest["Volume"]),
            "market_cap": info.get("marketCap"),
            "pe_ratio": info.get("trailingPE"),
            # trailing yield is a fraction (0.0031); info["dividendYield"] is already a percent
            "dividend_yield": info.get("trailingAnnualDividendYield"),
            # the latest dividend: Yahoo has no declaration date, so the ex-date is the earliest one shown
            "ex_dividend_date": _day(info.get("exDividendDate")),
            "dividend_pay_date": _day(info.get("dividendDate")),
            "last_dividend": info.get("lastDividendValue"),
            "timestamp": latest.name.isoformat(),
            # "timestamp" is the trading day; this is when Yahoo answered
            "fetched_at": datetime.now(timezone.utc).isoformat()
        }
        try:
            _redis().setex(key, settings.CACHE_TTL_REALTIME, json.dumps(quote))
        except Exception as e:
            logger.warning(f"Quote cache error: {e}")
        return quote
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching quote: {str(e)}")


@router.get("/history/{symbol}")
def get_stock_history(
    symbol: str,
    period: str = "1mo",
    interval: str = "1d"
):
    """
    Get historical data for a stock

    Parameters:
    - period: 1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, ytd, max
    - interval: 1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 1d, 5d, 1wk, 1mo, 3mo

    Example: /api/v1/stocks/history/AAPL?period=1y&interval=1d
    """
    if period not in PERIODS:
        raise HTTPException(status_code=400, detail=f"period must be one of: {', '.join(sorted(PERIODS))}")
    if interval not in INTERVALS:
        raise HTTPException(status_code=400, detail=f"interval must be one of: {', '.join(sorted(INTERVALS))}")
    try:
        ticker = yf.Ticker(symbol.upper())
        hist = complete_rows(ticker.history(period=period, interval=interval))

        if hist.empty:
            raise HTTPException(status_code=404, detail=f"No historical data found for {symbol}")

        # Convert to list of dicts
        data = []
        for idx, row in hist.iterrows():
            data.append({
                "timestamp": idx.isoformat(),
                "open": float(row["Open"]),
                "high": float(row["High"]),
                "low": float(row["Low"]),
                "close": float(row["Close"]),
                "volume": int(row["Volume"])
            })

        return {
            "symbol": symbol.upper(),
            "period": period,
            "interval": interval,
            "data": data
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error fetching history: {str(e)}")


@router.get("/search/{query}")
def search_stocks(query: str):
    """
    Search for stocks by company name or symbol (Yahoo Finance search)

    Example: /api/v1/stocks/search/apple
    """
    try:
        quotes = yf.Search(query, max_results=10, news_count=0).quotes
        return {
            "results": [
                {
                    "symbol": q["symbol"],
                    "name": q.get("longname") or q.get("shortname") or q["symbol"],
                    "exchange": q.get("exchDisp") or q.get("exchange") or "Unknown",
                    "type": q.get("typeDisp") or q.get("quoteType"),
                }
                for q in quotes
                if q.get("symbol")
            ]
        }
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Error searching stocks: {str(e)}")
