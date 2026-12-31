"""Pydantic schemas for ML endpoints"""
from datetime import date
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List


class ModelMetadata(BaseModel):
    """Model metadata"""
    trained_at: Optional[str] = None
    test_rmse: Optional[float] = None
    test_r2: Optional[float] = None
    test_baseline_rmse: Optional[float] = None  # rmse of predicting a return of zero, for a returns model
    baseline_improvement: Optional[float] = None  # how far the model's rmse is below that, as a fraction
    beats_baseline: Optional[bool] = None  # True from a 2% improvement. None when there is no baseline (price and direction targets, older models)


class PredictionResponse(BaseModel):
    """Single prediction response"""
    symbol: str
    model_type: str
    target_type: str
    horizon: int
    current_price: float
    prediction: float
    predicted_price: Optional[float] = None
    predicted_return: Optional[float] = None
    direction: Optional[str] = None
    confidence: Optional[float] = None
    timestamp: str
    model_metadata: ModelMetadata


class MultiHorizonPrediction(BaseModel):
    """Multi-horizon prediction response"""
    symbol: str
    model_type: str
    target_type: str
    predictions: Dict[str, Any]
    timestamp: str


class ModelInfo(BaseModel):
    """Information about a trained model"""
    model_type: str
    target_type: str
    horizon: int
    trained_at: str
    test_rmse: Optional[float] = None
    test_r2: Optional[float] = None
    test_baseline_rmse: Optional[float] = None  # rmse of predicting a return of zero, for a returns model
    baseline_improvement: Optional[float] = None  # how far the model's rmse is below that, as a fraction
    beats_baseline: Optional[bool] = None  # True from a 2% improvement. None when there is no baseline (price and direction targets, older models)
    n_features: int


class ModelListResponse(BaseModel):
    """List of available models"""
    symbol: str
    models_available: int
    models: List[ModelInfo]


class TrainingRequest(BaseModel):
    """Request to train a model"""
    symbol: str
    model_type: str = Field(default='xgboost', pattern='^xgboost$')
    target_type: str = Field(default='returns', pattern='^(returns|price|direction)$')
    horizon: int = Field(default=1, ge=1, le=30)
    days: int = Field(default=1500, ge=100, le=2000)  # calendar days: 1500 is about 1000 trading days


class TrainingQueued(BaseModel):
    """A training job was queued"""
    task_id: str
    symbol: str
    status: str = "queued"
    message: str


class TrainingStatus(BaseModel):
    """State of a training job: queued, running, success or failed"""
    task_id: str
    status: str
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class BacktestMetrics(BaseModel):
    """Backtest performance metrics"""
    total_return: float
    buy_hold_return: float
    excess_return: float
    annualized_return: float
    volatility: float
    sharpe_ratio: float
    max_drawdown: float
    calmar_ratio: float
    win_rate: float
    avg_win: float
    avg_loss: float
    profit_factor: float
    total_trades: int
    n_days: int


class BacktestResponse(BaseModel):
    """Backtest result"""
    symbol: str
    strategy: str
    strategy_params: Dict[str, Any]
    metrics: BacktestMetrics
    out_of_sample_from: str  # the first day of the model's test set: the backtest covers only days from here on
    message: str = "Backtest completed successfully"


class FeatureImportance(BaseModel):
    """Feature importance data"""
    feature: str
    importance: float


class FeatureImportanceResponse(BaseModel):
    """Feature importance response"""
    symbol: str
    model_type: str
    top_features: List[FeatureImportance]


class PredictionScorecard(BaseModel):
    """Logged predictions against what happened. The shares and errors are empty until one is measured."""
    logged: int
    measured: int
    first_session: Optional[date] = None
    direction_right: Optional[float] = None
    always_up_right: Optional[float] = None
    rmse: Optional[float] = None
    no_change_rmse: Optional[float] = None
