"""Model training task for Celery"""
import logging

from app.celery_app import celery_app
from app.core.db import SessionLocal
from app.models.portfolio import PortfolioHolding

logger = logging.getLogger(__name__)


@celery_app.task(bind=True)
def train_model_task(self, symbol: str, model_type: str, target_type: str, horizon: int, days: int):
    """Train and save one model. Runs on the slow queue: training takes minutes."""
    from app.ml.trainer import ModelTrainer  # imported here so the worker and tests do not load xgboost for every task

    db = SessionLocal()
    try:
        result = ModelTrainer().train_model(
            db, symbol, model_type=model_type, days=days, horizon=horizon, target_type=target_type, save_model=True
        )
        return {**result, "message": f"Model trained successfully for {symbol}"}
    except ValueError as e:  # no data for the symbol: the request was wrong, not the server
        logger.warning(f"Training {model_type} for {symbol} failed: {e}")
        return {"status": "failed", "error": str(e)}
    finally:
        db.close()


@celery_app.task
def train_holdings_task():
    """Weekly: queue one training per held stock, with the settings the stock page reads (the API defaults).

    shortcut: old model files are kept, about 130 KB per stock per week; prune when the ml-models volume matters.
    """
    db = SessionLocal()
    try:
        symbols = sorted(s for (s,) in db.query(PortfolioHolding.symbol).distinct())
    finally:
        db.close()
    for symbol in symbols:
        train_model_task.delay(symbol, "xgboost", "returns", 1, 1500)
    return {"queued": symbols}
