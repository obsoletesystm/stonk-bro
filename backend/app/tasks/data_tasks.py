"""Data fetching tasks for Celery"""
from celery.exceptions import SoftTimeLimitExceeded
import logging
from app.celery_app import celery_app
from app.core.db import SessionLocal
from app.models.stock import StockQuote
from app.services.data_fetcher import DataFetcher

logger = logging.getLogger(__name__)


@celery_app.task(bind=True)
def fetch_daily_data_task(self):
    """
    Fetch daily stock data for all portfolio holdings

    This task runs daily after market close to update
    stock prices, volumes, and technical indicators.
    """
    db = SessionLocal()
    try:
        logger.info("Starting daily data fetch task")

        fetcher = DataFetcher(db)

        # Get all unique symbols from portfolios
        symbols = fetcher.get_symbols_from_portfolios()

        if not symbols:
            logger.warning("No symbols found in portfolios")
            return {
                'status': 'skipped',
                'reason': 'No symbols in portfolios',
                'symbols_processed': 0
            }

        logger.info(f"Fetching data for {len(symbols)} symbols: {symbols}")

        results = {
            'symbols_processed': 0,
            'symbols_failed': 0,
            'failed_symbols': []
        }

        for symbol in symbols:
            try:
                # Five days, not one: a missed run is repaired, and the previous day's bar is
                # rewritten with its final close
                saved = fetcher.fetch_and_save(symbol, period='5d', use_cache=False)
                if saved == 0:
                    raise RuntimeError("no price rows saved")
                results['symbols_processed'] += 1
                logger.info(f"Successfully fetched data for {symbol}")

            except SoftTimeLimitExceeded:  # the time limit must stop the task, not be reported as an ordinary error
                raise
            except Exception as e:
                results['symbols_failed'] += 1
                results['failed_symbols'].append(symbol)
                logger.error(f"Error fetching data for {symbol}: {e}")

        logger.info(f"Daily data fetch complete. Processed: {results['symbols_processed']}, "
                   f"Failed: {results['symbols_failed']}")

        return results

    except Exception as e:
        logger.error(f"Error in daily data fetch task: {e}")
        raise
    finally:
        db.close()


@celery_app.task(bind=True)
def fetch_stock_data_task(self, symbol: str, period: str = '1mo'):
    """
    Fetch historical data for a specific symbol

    Args:
        symbol: Stock symbol to fetch
        period: Time period (1d, 5d, 1mo, 3mo, 6mo, 1y, etc.)

    Returns:
        Dict with fetch status
    """
    db = SessionLocal()
    try:
        logger.info(f"Fetching {period} data for {symbol}")

        fetcher = DataFetcher(db)
        saved = fetcher.fetch_and_save(symbol, period=period, use_cache=False)

        if saved == 0:
            logger.error(f"No {period} price rows saved for {symbol}")
            return {'status': 'failed', 'symbol': symbol, 'period': period, 'error': 'no rows saved'}

        logger.info(f"Saved {saved} {period} rows for {symbol}")

        return {
            'status': 'success',
            'symbol': symbol,
            'period': period,
            'rows_saved': saved
        }

    except SoftTimeLimitExceeded:  # the time limit must stop the task, not be reported as an ordinary error
        raise
    except Exception as e:
        logger.error(f"Error fetching data for {symbol}: {e}")
        return {
            'status': 'failed',
            'symbol': symbol,
            'period': period,
            'error': str(e)
        }
    finally:
        db.close()


def queue_history_if_missing(db, symbol: str) -> None:
    """Queue a five-year price fetch the first time a symbol is held.

    Indicators and models need history, and the daily job only adds one day at a time. A model
    needs years: about 200 rows are lost to the 200-day average and the lagged columns, and the
    rest is split into training, validation and test sets.
    Never raises: a broker or database problem must not fail adding a holding.
    """
    symbol = symbol.upper()
    try:
        if db.query(StockQuote.symbol).filter(StockQuote.symbol == symbol).first() is None:
            fetch_stock_data_task.delay(symbol, '5y')
    except Exception:
        logger.exception(f"Could not queue price history for {symbol}")
