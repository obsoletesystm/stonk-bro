"""Backtest: the math, and that the endpoint scores only days the model did not train on."""
from contextlib import ExitStack
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.celery_app import celery_app  # noqa: F401  imported before the stubbed import below, which forgets what it loads
from app.core.db import get_db
from app.ml.backtest import Backtester
from app.ml.features import FeatureEngineering
from app.models.stock import StockQuote
from app.tasks import ml_tasks  # noqa: F401

try:
    from app.api.v1.endpoints import ml
except ImportError:  # no torch outside the image: stub the model code while importing, which these tests never run
    import sys
    with patch.dict(sys.modules, {"app.ml.prediction_service": MagicMock()}):
        from app.api.v1.endpoints import ml


# The math

def test_returns_subtract_the_cost_of_each_change_of_position():
    bt = Backtester()  # 0.1% cost + 0.05% slippage = 0.0015 on every entry and exit
    df = bt.calculate_returns(np.array([0, 1, 1, 0]), np.array([0.10, 0.02, -0.01, 0.05]))
    assert df["strategy_return"].tolist() == pytest.approx([0.0, 0.02 - 0.0015, -0.01, -0.0015])
    assert df["cumulative_return"].iloc[-1] == pytest.approx(1.0185 * 0.99 * 0.9985)
    assert df["buy_hold_return"].iloc[-1] == pytest.approx(1.10 * 1.02 * 0.99 * 1.05)


def test_metrics_count_trades_drawdown_and_win_rate_over_days_in_a_position():
    bt = Backtester()
    df = bt.calculate_returns(np.array([0, 1, 1, 0]), np.array([0.10, 0.02, -0.01, 0.05]))
    m = bt.calculate_metrics(df)
    assert m["total_trades"] == 1  # one entry and one exit
    assert m["max_drawdown"] == pytest.approx(1.0185 * 0.99 * 0.9985 / 1.0185 - 1)
    # Two days in a position, one of them a win. The two days in cash are not losses.
    assert m["win_rate"] == 0.5


def test_a_strategy_that_never_trades_has_a_zero_win_rate_not_an_error():
    bt = Backtester()
    m = bt.calculate_metrics(bt.calculate_returns(np.zeros(5), np.array([0.01, -0.01, 0.02, 0.0, 0.01])))
    assert (m["win_rate"], m["total_trades"], m["total_return"]) == (0, 0, 0)


# The endpoint

SYMBOL = "T.TO"
FEATURES = ["rsi_14", "sma_20"]


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    StockQuote.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    rng = np.random.default_rng(3)
    price, today = 40.0, datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
    for i in range(700):
        price *= 1 + rng.normal(0.0005, 0.01)
        session.add(StockQuote(symbol=SYMBOL, timestamp=today - timedelta(days=699 - i), open=price, high=price * 1.01,
                               low=price * 0.99, close=price, volume=int(rng.integers(1000, 5000))))
    session.commit()
    yield session
    session.close()


@pytest.fixture
def features(db):
    return FeatureEngineering.create_all_features(db, SYMBOL, 2000, 1, "returns")


def serve(stack, db, meta, model):
    """The endpoint with a fake model and an identity scaler, on the test database."""
    registry = MagicMock()
    registry.get_latest_model.return_value = meta
    registry.load_model.return_value = model
    registry.load_scaler.return_value = SimpleNamespace(transform=lambda d: d.values)
    app = FastAPI()
    app.include_router(ml.router, prefix="/ml")
    app.dependency_overrides[get_db] = lambda: db
    stack.enter_context(patch.object(ml, "prediction_service", MagicMock(registry=registry)))
    stack.enter_context(patch.object(ml, "Backtester", Backtester))
    stack.enter_context(patch.object(ml, "FeatureEngineering", FeatureEngineering))
    return TestClient(app)


@pytest.fixture
def backtest(db):
    with ExitStack() as stack:
        def run(meta, model=None, **params):
            model = model or SimpleNamespace(predict=lambda X: np.full(len(X), 0.01))  # always long
            client = serve(stack, db, {"model_path": "m", "features": FEATURES, **meta}, model)
            return client.post(f"/ml/{SYMBOL}/backtest", params=params)

        yield run


def test_only_days_from_the_test_set_on_are_scored(backtest, features):
    start = features.index[400]
    r = backtest({"test_start": start.isoformat()})
    after = features[features.index >= start]
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["out_of_sample_from"] == start.isoformat()
    assert body["metrics"]["n_days"] == len(after) - 1  # the newest day has no next day to earn
    # Holding every day earns what the price did over exactly those days, not the days before
    assert body["metrics"]["buy_hold_return"] == pytest.approx(after["close"].iloc[-1] / after["close"].iloc[0] - 1)


def test_a_model_with_no_recorded_test_start_is_refused(backtest):
    r = backtest({})
    assert r.status_code == 404 and "Train it again" in r.json()["detail"]


@pytest.mark.parametrize("target_type", ["price", "direction"])
def test_only_a_returns_model_can_be_backtested(backtest, features, target_type):
    r = backtest({"test_start": features.index[400].isoformat()}, target_type=target_type)
    assert r.status_code == 422


def test_too_few_days_after_training_is_a_400_not_a_meaningless_number(backtest, features):
    r = backtest({"test_start": features.index[-10].isoformat()})
    assert r.status_code == 400 and "at least 20" in r.json()["detail"]


def test_the_horizon_does_not_change_how_a_day_is_scored(backtest, features):
    """A 5-day model is still held one day at a time: its 5-day target is not compounded daily."""
    start = features.index[400].isoformat()
    one = backtest({"test_start": start, "horizon": 1}).json()
    five = backtest({"test_start": start, "horizon": 5}).json()
    assert one["metrics"] == five["metrics"]


def test_a_sequence_model_skips_the_days_it_needs_to_fill_its_first_window(backtest, features):
    seq = 5
    model = SimpleNamespace(sequence_length=seq, predict=lambda X: np.full(len(X) - seq, 0.01))
    start = features.index[400]
    r = backtest({"test_start": start.isoformat()}, model=model, model_type="lstm")
    assert r.status_code == 200, r.text
    assert r.json()["metrics"]["n_days"] == len(features[features.index >= start]) - 1 - seq
