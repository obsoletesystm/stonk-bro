"""ML prediction endpoints"""
from celery.result import AsyncResult
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Optional, List

from app.celery_app import celery_app
from app.core.db import get_db
from app.ml.prediction_service import PredictionService
from app.ml.backtest import Backtester
from app.ml.features import FeatureEngineering
from app.schemas import ml as ml_schemas
from app.tasks.ml_tasks import train_model_task
import logging

logger = logging.getLogger(__name__)

router = APIRouter()

MIN_BACKTEST_DAYS = 20  # fewer days than this say nothing about a strategy

# Initialize services
prediction_service = PredictionService()


@router.get("/{symbol}/predict", response_model=ml_schemas.PredictionResponse)
def predict_stock(
    symbol: str,
    model_type: str = 'xgboost',
    target_type: str = 'returns',
    horizon: int = 1,
    db: Session = Depends(get_db)
):
    """
    Make a price prediction for a stock

    Args:
        symbol: Stock symbol
        model_type: Type of model ('xgboost' or 'lstm')
        target_type: Type of prediction ('returns', 'price', 'direction')
        horizon: Prediction horizon in days
        db: Database session

    Returns:
        Prediction result
    """
    try:
        result = prediction_service.predict(
            db, symbol, model_type, target_type, horizon
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error making prediction for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{symbol}/predict/multi-horizon", response_model=ml_schemas.MultiHorizonPrediction)
def predict_multi_horizon(
    symbol: str,
    model_type: str = 'xgboost',
    target_type: str = 'returns',
    db: Session = Depends(get_db)
):
    """
    Make predictions for multiple time horizons

    Args:
        symbol: Stock symbol
        model_type: Type of model
        target_type: Type of prediction
        db: Database session

    Returns:
        Multi-horizon predictions
    """
    try:
        result = prediction_service.predict_multiple_horizons(
            db, symbol, [1, 5, 10, 20], model_type, target_type
        )
        return result
    except Exception as e:
        logger.error(f"Error making multi-horizon prediction for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{symbol}/models", response_model=ml_schemas.ModelListResponse)
def get_models(symbol: str):
    """
    Get information about available models for a symbol

    Args:
        symbol: Stock symbol

    Returns:
        List of available models
    """
    try:
        result = prediction_service.get_model_info(symbol)
        return result
    except Exception as e:
        logger.error(f"Error getting models for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{symbol}/train", response_model=ml_schemas.TrainingQueued, status_code=202)
def train_model(symbol: str, request: ml_schemas.TrainingRequest):
    """
    Queue a model training job and return its id. Training takes minutes, so it runs on the
    slow worker; poll GET /ml/train/{task_id} for the result.
    """
    symbol = symbol.upper()
    task = train_model_task.delay(symbol, request.model_type, request.target_type, request.horizon, request.days)
    return {"task_id": task.id, "symbol": symbol, "message": f"Training queued for {symbol}"}


@router.get("/train/{task_id}", response_model=ml_schemas.TrainingStatus)
def get_training_status(task_id: str):
    """State of a training job. A job for a symbol with no data ends as failed with the reason."""
    result = AsyncResult(task_id, app=celery_app)
    if result.state == "SUCCESS":
        outcome = result.result
        if outcome.get("status") == "failed":
            return {"task_id": task_id, "status": "failed", "error": outcome["error"]}
        return {"task_id": task_id, "status": "success", "result": outcome}
    if result.state == "FAILURE":
        return {"task_id": task_id, "status": "failed", "error": str(result.result)}
    return {"task_id": task_id, "status": "running" if result.state == "STARTED" else "queued"}


@router.post("/{symbol}/backtest", response_model=ml_schemas.BacktestResponse)
def run_backtest(
    symbol: str,
    model_type: str = 'xgboost',
    target_type: str = 'returns',
    strategy: str = 'simple',
    threshold: float = 0.0,
    db: Session = Depends(get_db)
):
    """
    Run backtest for a trained model

    The backtest covers only the days after the model's training data: from the first day of its
    test set to today. Days it trained on would make any model look good. It holds one day at a time:
    a day's position comes from that day's prediction and earns the next day's price change.

    Args:
        symbol: Stock symbol
        model_type: Type of model
        target_type: Must be 'returns'. A price or direction model predicts something that is not a return.
        strategy: Trading strategy
        threshold: Strategy threshold
        db: Database session

    Returns:
        Backtest results
    """
    if target_type != 'returns':
        raise HTTPException(status_code=422, detail="A backtest needs a returns model (target_type=returns)")
    try:
        # Get model
        model_metadata = prediction_service.registry.get_latest_model(
            symbol, model_type, target_type
        )

        if not model_metadata:
            raise HTTPException(
                status_code=404,
                detail=f"No model found for {symbol}"
            )
        test_start = model_metadata.get('test_start')
        if not test_start:
            raise HTTPException(
                status_code=404,
                detail="This model does not record where its test set starts, so a backtest cannot tell which days it trained on. Train it again."
            )

        # Load model
        model = prediction_service.registry.load_model(
            model_metadata['model_path'],
            model_type
        )

        # The newest 2000 days, then only those the model did not train on
        df = FeatureEngineering.create_all_features(db, symbol, 2000, 1, 'returns')
        if df.empty:
            raise HTTPException(status_code=404, detail=f"No data for {symbol}")
        df['next_day_return'] = df['close'].pct_change().shift(-1)
        df = df[df.index >= pd.Timestamp(test_start)].dropna(subset=['next_day_return'])

        # Get features
        feature_cols = model_metadata['features']
        X = df[feature_cols].values
        y = df['next_day_return'].values
        prices = df['close'].values

        # Scale features the way the model was trained
        scaler = prediction_service.registry.load_scaler(model_metadata)
        X_scaled = scaler.transform(pd.DataFrame(X, columns=feature_cols))

        # Make predictions
        predictions = model.predict(X_scaled)

        # Align arrays (account for sequence length if LSTM)
        if model_type.lower() == 'lstm':
            seq_len = model.sequence_length
            predictions_aligned = predictions[:len(y) - seq_len]
            y_aligned = y[seq_len:]
            prices_aligned = prices[seq_len:]
        else:
            predictions_aligned = predictions
            y_aligned = y
            prices_aligned = prices

        if len(y_aligned) < MIN_BACKTEST_DAYS:
            raise HTTPException(
                status_code=400,
                detail=f"Only {len(y_aligned)} days after the model's training data, need at least {MIN_BACKTEST_DAYS}. Try again when more days have passed."
            )

        # Run backtest
        backtester = Backtester()
        result = backtester.run_backtest(
            predictions_aligned,
            y_aligned,
            prices_aligned,
            strategy=strategy,
            threshold=threshold
        )

        # Remove detailed returns from response (can be large)
        result_clean = {
            'symbol': symbol,
            'strategy': result['strategy'],
            'strategy_params': result['strategy_params'],
            'metrics': result['metrics'],
            'out_of_sample_from': test_start
        }

        return result_clean

    except HTTPException:
        raise
    except ValueError as e:  # for example a model saved before scalers were kept
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error running backtest for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{symbol}/feature-importance", response_model=ml_schemas.FeatureImportanceResponse)
def get_feature_importance(
    symbol: str,
    model_type: str = 'xgboost',
    target_type: str = 'returns',
    top_n: int = 20
):
    """
    Get feature importance for a trained XGBoost model

    Args:
        symbol: Stock symbol
        model_type: Type of model (must be 'xgboost')
        target_type: Type of prediction
        top_n: Number of top features to return

    Returns:
        Feature importance data
    """
    if model_type.lower() != 'xgboost':
        raise HTTPException(
            status_code=400,
            detail="Feature importance only available for XGBoost models"
        )

    try:
        # Get model
        model_metadata = prediction_service.registry.get_latest_model(
            symbol, model_type, target_type
        )

        if not model_metadata:
            raise HTTPException(
                status_code=404,
                detail=f"No {model_type} model found for {symbol}"
            )

        # Load model
        model = prediction_service.registry.load_model(
            model_metadata['model_path'],
            model_type
        )

        # Get feature importance
        feature_cols = model_metadata['features']
        importance_df = model.get_feature_importance(feature_cols, top_n)

        return {
            'symbol': symbol,
            'model_type': model_type,
            'top_features': importance_df.to_dict('records')
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting feature importance for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Add pandas import for backtest endpoint
import pandas as pd
