"""Data fetching service with rate limiting and caching"""
import logging
import yfinance as yf
import requests
from typing import Optional, Dict, List
from datetime import datetime, timedelta, timezone
import redis
import json
import time
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import dialect_insert
from app.models.stock import StockQuote

logger = logging.getLogger(__name__)


def complete_rows(hist):
    """Drop Yahoo rows with a blank value: one would fail the whole load, or be saved as NaN."""
    return hist if hist.empty else hist.dropna(subset=["Open", "High", "Low", "Close", "Volume"])


def require_price(symbol: str) -> None:
    """Refuse a symbol Yahoo has no price for: a typo, or a Toronto stock typed without .TO, would be
    saved, treated as a US listing and never priced or alerted on."""
    try:
        # 5 days, not 1: a thinly traded stock can go a day without a trade
        found = not complete_rows(yf.Ticker(symbol.upper()).history(period="5d")).empty
    except Exception as e:
        logger.warning(f"Error checking symbol {symbol}: {e}")
        found = False
    if not found:
        raise HTTPException(status_code=422, detail=(
            f"No price found for {symbol.upper()}. Toronto stocks need .TO, for example SHOP.TO. "
            "If the symbol is right, Yahoo may be unavailable: try again."))


# How long a price stands in when Yahoo gives none: long enough to span a holiday weekend
LAST_QUOTE_TTL = 7 * 86400


class DataFetcher:
    """Service for fetching stock data from various sources"""

    def __init__(self, db: Session, cache_client: Optional[redis.Redis] = None):
        self.db = db
        self.cache = cache_client or redis.from_url(settings.REDIS_URL)
        self.alpha_vantage_key = settings.ALPHA_VANTAGE_KEY
        self.last_request_time = {}  # Track last request time per source

    def _rate_limit(self, source: str, min_interval: float = 12.0):
        """
        Rate limiting for API calls

        Alpha Vantage: 5 calls/minute = 12 seconds between calls
        yfinance: No official limit, but be respectful (1 second)
        """
        if source in self.last_request_time:
            elapsed = time.time() - self.last_request_time[source]
            if elapsed < min_interval:
                sleep_time = min_interval - elapsed
                logger.debug(f"Rate limiting {source}: sleeping {sleep_time:.2f}s")
                time.sleep(sleep_time)

        self.last_request_time[source] = time.time()

    def _get_cache_key(self, symbol: str, data_type: str) -> str:
        """Generate cache key"""
        return f"stock:{symbol}:{data_type}"

    def _get_cached(self, key: str) -> Optional[Dict]:
        """Get data from cache"""
        try:
            data = self.cache.get(key)
            if data:
                return json.loads(data)
        except Exception as e:
            logger.warning(f"Cache error: {e}")
        return None

    def _set_cached(self, key: str, data: Dict, ttl: int):
        """Set data in cache"""
        try:
            self.cache.setex(key, ttl, json.dumps(data))
        except Exception as e:
            logger.warning(f"Cache error: {e}")

    def fetch_historical_yfinance(
        self,
        symbol: str,
        period: str = "1y",
        interval: str = "1d",
        use_cache: bool = True
    ) -> List[Dict]:
        """
        Fetch historical data from yfinance (primary source)

        Args:
            symbol: Stock symbol
            period: 1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, ytd, max
            interval: 1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 1d, 5d, 1wk, 1mo, 3mo
            use_cache: Scheduled jobs pass False. The cache lives 24h and a daily job runs
                about every 24h, so it would often be served yesterday's answer.

        Returns:
            List of price data dictionaries
        """
        # Check cache first
        cache_key = self._get_cache_key(symbol, f"history_{period}_{interval}")
        cached = self._get_cached(cache_key) if use_cache else None
        if cached:
            logger.debug(f"Cache hit for {symbol} {period}")
            return cached

        logger.info(f"Fetching {symbol} from yfinance (period={period}, interval={interval})")

        # Rate limit (be nice to yfinance)
        self._rate_limit("yfinance", min_interval=1.0)

        try:
            ticker = yf.Ticker(symbol)
            hist = complete_rows(ticker.history(period=period, interval=interval))

            if hist.empty:
                logger.warning(f"No data returned for {symbol}")
                return []

            data = []
            for timestamp, row in hist.iterrows():
                data.append({
                    "symbol": symbol.upper(),
                    "timestamp": timestamp.isoformat(),
                    "open": float(row["Open"]),
                    "high": float(row["High"]),
                    "low": float(row["Low"]),
                    "close": float(row["Close"]),
                    "volume": int(row["Volume"]),
                    "adjusted_close": float(row.get("Close", row["Close"]))  # yfinance auto-adjusts
                })

            # Cache the data
            self._set_cached(cache_key, data, settings.CACHE_TTL_HISTORICAL)

            logger.info(f"Fetched {len(data)} records for {symbol}")
            return data

        except Exception as e:
            logger.warning(f"Error fetching {symbol} from yfinance: {e}")
            return []

    def fetch_quote_yfinance(self, symbol: str, rate_limit: bool = True) -> Optional[Dict]:
        """
        Fetch current quote from yfinance. A web request passes rate_limit=False: the sleep exists for
        loops over many symbols, and the 5 minute cache already keeps a page from asking often.

        Returns:
            Quote data dictionary. When Yahoo gives nothing, the last quote it did give (up to a week old),
            so a portfolio total does not jump. None if there is none.
        """
        # Check cache first
        cache_key = self._get_cache_key(symbol, "quote")
        cached = self._get_cached(cache_key)
        if cached:
            return cached
        last_key = self._get_cache_key(symbol, "last_quote")

        logger.info(f"Fetching quote for {symbol} from yfinance")

        if rate_limit:
            self._rate_limit("yfinance", min_interval=1.0)

        try:
            ticker = yf.Ticker(symbol)
            hist = complete_rows(ticker.history(period="1d"))

            if hist.empty:
                return self._get_cached(last_key)

            latest = hist.iloc[-1]
            quote = {
                "symbol": symbol.upper(),
                "timestamp": latest.name.isoformat(),
                "open": float(latest["Open"]),
                "high": float(latest["High"]),
                "low": float(latest["Low"]),
                "close": float(latest["Close"]),
                "volume": int(latest["Volume"]),
                "adjusted_close": float(latest["Close"]),
                # "timestamp" is the trading day; this is when Yahoo answered
                "fetched_at": datetime.now(timezone.utc).isoformat()
            }

            # Cache for 5 minutes during market hours
            self._set_cached(cache_key, quote, settings.CACHE_TTL_REALTIME)
            self._set_cached(last_key, quote, LAST_QUOTE_TTL)

            return quote

        except Exception as e:
            logger.warning(f"Error fetching quote for {symbol}: {e}")
            return self._get_cached(last_key)

    def fetch_historical_alpha_vantage(
        self,
        symbol: str,
        outputsize: str = "compact"
    ) -> List[Dict]:
        """
        Fetch historical data from Alpha Vantage (fallback/supplement)

        Args:
            symbol: Stock symbol
            outputsize: "compact" (100 days) or "full" (20+ years)

        Returns:
            List of price data dictionaries
        """
        if not self.alpha_vantage_key:
            logger.warning("Alpha Vantage API key not configured")
            return []

        # Check cache first
        cache_key = self._get_cache_key(symbol, f"av_history_{outputsize}")
        cached = self._get_cached(cache_key)
        if cached:
            logger.debug(f"Cache hit for {symbol} (Alpha Vantage)")
            return cached

        logger.info(f"Fetching {symbol} from Alpha Vantage (outputsize={outputsize})")

        # Rate limit (5 calls/minute)
        self._rate_limit("alpha_vantage", min_interval=12.0)

        try:
            url = "https://www.alphavantage.co/query"
            params = {
                "function": "TIME_SERIES_DAILY_ADJUSTED",
                "symbol": symbol,
                "outputsize": outputsize,
                "apikey": self.alpha_vantage_key
            }

            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()

            result = response.json()

            if "Error Message" in result:
                logger.warning(f"Alpha Vantage error: {result['Error Message']}")
                return []

            if "Note" in result:
                logger.warning(f"Alpha Vantage rate limit: {result['Note']}")
                return []

            time_series = result.get("Time Series (Daily)", {})

            data = []
            for date_str, values in time_series.items():
                data.append({
                    "symbol": symbol.upper(),
                    "timestamp": f"{date_str}T16:00:00",  # Market close
                    "open": float(values["1. open"]),
                    "high": float(values["2. high"]),
                    "low": float(values["3. low"]),
                    "close": float(values["4. close"]),
                    "volume": int(values["6. volume"]),
                    "adjusted_close": float(values["5. adjusted close"])
                })

            # Cache the data
            self._set_cached(cache_key, data, settings.CACHE_TTL_HISTORICAL)

            logger.info(f"Fetched {len(data)} records for {symbol} from Alpha Vantage")
            return data

        except Exception as e:
            logger.warning(f"Error fetching {symbol} from Alpha Vantage: {e}")
            return []

    # Rows per INSERT: 8 columns each keeps a statement well under the 32767 bind limit
    _SAVE_CHUNK = 500

    def save_to_database(self, data: List[Dict]) -> int:
        """
        Save price data to database (upsert) with one INSERT ... ON CONFLICT per chunk

        A malformed row is skipped and the rest are kept. A symbol and timestamp that appears twice
        keeps the last row, because PostgreSQL refuses to update the same row twice in one statement.

        Returns:
            Number of records saved
        """
        rows = {}
        for record in data or []:
            try:
                timestamp = datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00"))
                rows[(record["symbol"], timestamp)] = {
                    "symbol": record["symbol"],
                    "timestamp": timestamp,
                    "open": record["open"],
                    "high": record["high"],
                    "low": record["low"],
                    "close": record["close"],
                    "volume": record["volume"],
                    "adjusted_close": record.get("adjusted_close"),
                }
            except Exception as e:
                logger.warning(f"Skipping malformed price row: {e}")

        if not rows:
            return 0

        insert = dialect_insert(self.db)

        values = list(rows.values())
        try:
            for i in range(0, len(values), self._SAVE_CHUNK):
                stmt = insert(StockQuote).values(values[i:i + self._SAVE_CHUNK])
                stmt = stmt.on_conflict_do_update(
                    index_elements=["symbol", "timestamp"],
                    set_={c: stmt.excluded[c] for c in ("open", "high", "low", "close", "volume", "adjusted_close")},
                )
                self.db.execute(stmt)
            self.db.commit()
        except Exception as e:
            logger.exception(f"Error saving price rows: {e}")
            self.db.rollback()
            return 0

        logger.info(f"Saved {len(values)} records to database")
        return len(values)

    def fetch_and_save(
        self,
        symbol: str,
        period: str = "1y",
        source: str = "yfinance",
        use_cache: bool = True
    ) -> int:
        """
        Fetch data and save to database (convenience method)

        Args:
            symbol: Stock symbol
            period: Period to fetch (yfinance format)
            source: "yfinance" or "alpha_vantage"

        Returns:
            Number of records saved
        """
        if source == "yfinance":
            data = self.fetch_historical_yfinance(symbol, period=period, use_cache=use_cache)
        elif source == "alpha_vantage":
            outputsize = "full" if period in ["5y", "10y", "max"] else "compact"
            data = self.fetch_historical_alpha_vantage(symbol, outputsize=outputsize)
        else:
            logger.warning(f"Unknown source: {source}")
            return 0

        return self.save_to_database(data)

    def get_symbols_from_portfolios(self) -> List[str]:
        """
        Get all unique symbols from portfolio holdings

        Returns:
            List of stock symbols
        """
        from app.models.portfolio import PortfolioHolding

        holdings = self.db.query(PortfolioHolding.symbol).distinct().all()
        return [h.symbol for h in holdings]
