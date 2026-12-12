"""ML pipeline: the newest day is predicted from, the test set and predictions are scaled like training."""
import json
import sys
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import joblib
import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.ml.features import FeatureEngineering
from app.models.stock import StockQuote

try:
    from app.ml import prediction_service as ps, trainer as trainer_mod
except ImportError:  # no torch or xgboost outside the image: stub the two model files, which these tests never run
    with patch.dict(sys.modules, {n: MagicMock() for n in ("app.ml.models.lstm_model", "app.ml.models.xgboost_model")}):
        from app.ml import prediction_service as ps, trainer as trainer_mod

DAYS = 600


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    StockQuote.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    rng = np.random.default_rng(1)
    # Midnight, like a real daily bar: a later hour would put today's row in the future for part of the day
    price, today = 40.0, datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    for i in range(DAYS):
        price *= 1 + rng.normal(0, 0.01)
        session.add(StockQuote(symbol="T.TO", timestamp=today - timedelta(days=DAYS - 1 - i), open=price, high=price * 1.01,
                               low=price * 0.99, close=price, volume=int(rng.integers(1000, 5000))))
    session.commit()
    yield session
    session.close()


def newest_close(db):
    return db.query(StockQuote).order_by(StockQuote.timestamp.desc()).first().close


def test_a_prediction_keeps_the_newest_rows_that_training_drops(db):
    train = FeatureEngineering.create_all_features(db, "T.TO", 500, 5, "returns")
    predict = FeatureEngineering.create_all_features(db, "T.TO", 500, 5, "returns", for_prediction=True)
    assert len(predict) - len(train) == 5  # no future price yet for the newest 5 days
    assert predict["target"].iloc[-5:].isna().all() and predict["target"].iloc[:-5].notna().all()
    assert predict["close"].iloc[-1] == newest_close(db)
    assert train["close"].iloc[-1] != newest_close(db)


def test_direction_has_no_label_where_the_future_price_is_unknown(db):
    train = FeatureEngineering.create_all_features(db, "T.TO", 500, 3, "direction")
    predict = FeatureEngineering.create_all_features(db, "T.TO", 500, 3, "direction", for_prediction=True)
    assert predict["target"].iloc[-3:].isna().all()  # not labelled "down"
    assert len(predict) - len(train) == 3
    assert set(train["target"].unique()) <= {0.0, 1.0}


class FakeModel:
    """Stands in for XGBoost: records what it is given."""
    def __init__(self):
        self.evaluated_on = None
        self.predicted_on = None
        self.rmse = 0.01

    def evaluate(self, X, y):
        self.evaluated_on = X
        self.evaluated_y = y
        return {"rmse": self.rmse, "r2": 0.0}

    def predict(self, X):
        self.predicted_on = X
        return np.full(len(X), 0.01)

    def save_model(self, path):
        open(path, "wb").write(b"x")

    def get_feature_importance(self, cols, top_n=20):
        return pd.DataFrame({"feature": cols[:2], "importance": [1.0, 0.5]})


def train(db, tmp_path, horizon=1, fake=None, target_type="returns"):
    fake = fake or FakeModel()
    trainer = trainer_mod.ModelTrainer(model_dir=str(tmp_path))
    with patch.object(trainer, "train_xgboost", return_value=fake):
        trainer.train_model(db, "T.TO", model_type="xgboost", days=500, horizon=horizon, target_type=target_type)
    return trainer, fake


def test_a_year_of_history_is_refused_not_trained_on(db, tmp_path):
    """One year leaves about 50 usable rows after the 200-day average and the lags: too few to learn from."""
    cutoff = datetime.now() - timedelta(days=365)
    db.query(StockQuote).filter(StockQuote.timestamp < cutoff).delete()
    db.commit()
    trainer = trainer_mod.ModelTrainer(model_dir=str(tmp_path))
    with patch.object(trainer, "train_xgboost") as fit, pytest.raises(ValueError, match="at least 300"):
        trainer.train_model(db, "T.TO", model_type="xgboost", days=500, horizon=1, target_type="returns")
    fit.assert_not_called()
    assert not list(tmp_path.glob("*"))  # nothing saved


def test_the_metadata_records_the_first_day_of_the_test_set(db, tmp_path):
    """A backtest starts here, because every earlier day was trained on."""
    trainer, _ = train(db, tmp_path)
    df = FeatureEngineering.create_all_features(db, "T.TO", 500, 1, "returns")
    X_train, X_val = trainer.prepare_data(df)[:2]
    assert metadata(tmp_path)["test_start"] == df.index[len(X_train) + len(X_val)].isoformat()


def test_the_baseline_is_a_forecast_of_zero_and_always_up():
    base = trainer_mod.baseline_metrics(np.array([0.1, 0.1, 0.2, -0.2]), "returns")
    assert base["baseline_rmse"] == pytest.approx(np.sqrt(0.025))
    assert base["baseline_mae"] == pytest.approx(0.15)
    assert base["baseline_direction_accuracy"] == 0.75  # up on three days of four
    assert trainer_mod.baseline_metrics(np.array([100.0, 101.0]), "price") == {}  # no zero forecast for a price
    assert trainer_mod.baseline_metrics(np.array([]), "returns") == {}


@pytest.mark.parametrize("rmse, beats", [(1e-9, True), (1.0, False)])
def test_a_saved_model_records_the_baseline_and_whether_it_beat_it(db, tmp_path, rmse, beats):
    fake = FakeModel()
    fake.rmse = rmse
    trainer, _ = train(db, tmp_path, fake=fake)
    meta = metadata(tmp_path)["test_metrics"]

    df = FeatureEngineering.create_all_features(db, "T.TO", 500, 1, "returns")
    y_test = trainer.prepare_data(df)[5]
    assert meta["baseline_rmse"] == pytest.approx(np.sqrt(np.mean(y_test ** 2)))
    assert meta["beats_baseline"] is beats


@pytest.mark.parametrize("relative_rmse, beats", [(0.97, True), (0.99, False)])
def test_a_small_margin_over_the_baseline_is_saved_but_does_not_count(db, tmp_path, relative_rmse, beats):
    trainer = trainer_mod.ModelTrainer(model_dir=str(tmp_path))
    df = FeatureEngineering.create_all_features(db, "T.TO", 500, 1, "returns")
    baseline = trainer_mod.baseline_metrics(trainer.prepare_data(df)[5], "returns")["baseline_rmse"]
    fake = FakeModel()
    fake.rmse = baseline * relative_rmse
    train(db, tmp_path, fake=fake)
    saved = metadata(tmp_path)["test_metrics"]
    assert saved["beats_baseline"] is beats
    assert saved["baseline_improvement"] == pytest.approx(1 - relative_rmse)


def test_a_model_saved_under_the_old_rule_is_judged_by_its_numbers(db, tmp_path):
    """The first LSTM was saved with beats_baseline true for a 0.04% margin. It is not retrained, so it is re-judged."""
    train(db, tmp_path)
    (path,) = tmp_path.glob("*_metadata.json")
    meta = json.loads(path.read_text())
    meta["test_metrics"].update({"rmse": 0.9996, "baseline_rmse": 1.0, "beats_baseline": True})
    path.write_text(json.dumps(meta))
    service = ps.PredictionService(model_dir=str(tmp_path))
    with patch.object(service.registry, "load_model", return_value=FakeModel()):
        served = service.predict(db, "T.TO", "xgboost", "returns", 1)["model_metadata"]
    listed = service.get_model_info("T.TO")["models"][0]
    assert served["beats_baseline"] is False and listed["beats_baseline"] is False
    assert served["baseline_improvement"] == pytest.approx(0.0004) == pytest.approx(listed["baseline_improvement"])


@pytest.mark.parametrize("seq", [20, 60])  # 60 is longer than this fixture's validation set, so the days must come from training too
def test_a_sequence_model_is_scored_on_every_test_day_with_the_days_before_in_front(db, tmp_path, seq):
    """Its windows need sequence_length earlier days. Without them the first test days could not be scored."""
    fake = FakeModel()
    fake.sequence_length = seq
    trainer, _ = train(db, tmp_path, fake=fake)
    df = FeatureEngineering.create_all_features(db, "T.TO", 500, 1, "returns")
    X_train, X_val, X_test, y_train, y_val, y_test, cols = trainer.prepare_data(df)
    scaler = joblib.load(metadata(tmp_path)["scaler_path"])
    everything = scaler.transform(pd.DataFrame(np.vstack([X_train, X_val, X_test]), columns=cols))

    assert len(fake.evaluated_on) == len(X_test) + seq
    assert np.allclose(fake.evaluated_on, everything[-(len(X_test) + seq):])
    assert np.allclose(fake.evaluated_y, np.concatenate([y_train, y_val, y_test])[-(len(X_test) + seq):])
    # The baseline covers the same test days the model is scored on
    assert metadata(tmp_path)["test_metrics"]["baseline_rmse"] == pytest.approx(np.sqrt(np.mean(y_test ** 2)))


class FakeLSTM(FakeModel):
    """Stands in for the LSTM and records what it is trained on."""
    made = []

    def __init__(self, input_size, **kwargs):
        super().__init__()
        self.sequence_length = kwargs.get("sequence_length", 60)
        self.trained_on = None
        FakeLSTM.made.append(self)

    def train(self, X_train, y_train, X_val, y_val, verbose=True):
        self.trained_on = (X_train, y_train, X_val, y_val)


def test_the_lstm_validation_set_gets_the_last_training_days_in_front(db, tmp_path):
    """A validation set shorter than one window made the window count negative, which fails."""
    FakeLSTM.made.clear()
    trainer = trainer_mod.ModelTrainer(model_dir=str(tmp_path))
    with patch.object(trainer_mod, "LSTMPredictor", FakeLSTM):
        trainer.train_model(db, "T.TO", model_type="lstm", days=500, horizon=1, target_type="returns")
    (model,) = FakeLSTM.made
    seq = model.sequence_length
    X_train, y_train, X_val, y_val = model.trained_on

    df = FeatureEngineering.create_all_features(db, "T.TO", 500, 1, "returns")
    real_val = len(trainer.prepare_data(df)[1])
    assert real_val < seq  # the short case this fixture produces
    assert len(X_val) - seq == real_val >= 0  # one window per validation day
    assert np.allclose(X_val[:seq], X_train[-seq:]) and np.allclose(y_val[:seq], y_train[-seq:])


def test_a_price_model_gets_no_baseline_and_no_verdict(db, tmp_path):
    train(db, tmp_path, target_type="price")
    meta = metadata(tmp_path)["test_metrics"]
    assert "baseline_rmse" not in meta and "beats_baseline" not in meta


def test_the_baseline_reaches_the_prediction_and_the_model_list(db, tmp_path):
    fake = FakeModel()
    fake.rmse = 1.0
    train(db, tmp_path, fake=fake)
    service = ps.PredictionService(model_dir=str(tmp_path))
    with patch.object(service.registry, "load_model", return_value=FakeModel()):
        served = service.predict(db, "T.TO", "xgboost", "returns", 1)["model_metadata"]
    listed = service.get_model_info("T.TO")["models"][0]
    assert served["beats_baseline"] is False and listed["beats_baseline"] is False
    assert served["test_baseline_rmse"] == listed["test_baseline_rmse"] > 0


def metadata(tmp_path):
    (path,) = tmp_path.glob("*_metadata.json")
    return json.loads(path.read_text())


def test_the_test_set_is_scaled_with_the_training_scaler_and_the_scaler_is_saved(db, tmp_path):
    trainer, fake = train(db, tmp_path)
    meta = metadata(tmp_path)
    scaler = joblib.load(meta["scaler_path"])

    df = FeatureEngineering.create_all_features(db, "T.TO", 500, 1, "returns")
    splits = trainer.prepare_data(df)
    X_test, cols = splits[2], splits[6]
    expected = scaler.transform(pd.DataFrame(X_test, columns=cols))
    assert np.allclose(fake.evaluated_on, expected)
    assert not np.allclose(fake.evaluated_on.mean(axis=0), 0, atol=1e-6)  # a scaler fitted on the test set would centre it


def test_a_prediction_uses_the_saved_scaler_and_the_newest_day(db, tmp_path):
    train(db, tmp_path)
    meta = metadata(tmp_path)
    scaler = joblib.load(meta["scaler_path"])
    service = ps.PredictionService(model_dir=str(tmp_path))
    served = FakeModel()
    with patch.object(service.registry, "load_model", return_value=served):
        result = service.predict(db, "T.TO", "xgboost", "returns", 1)

    assert result["current_price"] == pytest.approx(newest_close(db))
    last = FeatureEngineering.create_all_features(db, "T.TO", 500, 1, "returns", for_prediction=True)[meta["features"]].iloc[[-1]]
    assert np.allclose(served.predicted_on, scaler.transform(pd.DataFrame(last.values, columns=meta["features"])))


def test_a_model_saved_without_a_scaler_asks_to_be_trained_again(db, tmp_path):
    train(db, tmp_path)
    (path,) = tmp_path.glob("*_metadata.json")
    meta = json.loads(path.read_text())
    del meta["scaler_path"]
    path.write_text(json.dumps(meta))
    with patch.object(ps.ModelRegistry, "load_model", return_value=FakeModel()), pytest.raises(ValueError, match="Train it again"):
        ps.PredictionService(model_dir=str(tmp_path)).predict(db, "T.TO", "xgboost", "returns", 1)


def test_a_retrained_model_is_used_instead_of_the_cached_one(db, tmp_path):
    train(db, tmp_path)
    (path,) = tmp_path.glob("*_metadata.json")
    first = json.loads(path.read_text())
    newer = {**first, "timestamp": "29991231_000000", "model_path": str(tmp_path / "newer.pkl")}
    served = {first["model_path"]: FakeModel(), newer["model_path"]: FakeModel()}
    service = ps.PredictionService(model_dir=str(tmp_path))
    with patch.object(service.registry, "load_model", side_effect=lambda p, t: served[p]):
        service.predict(db, "T.TO", "xgboost", "returns", 1)
        (tmp_path / "T.TO_xgboost_returns_29991231_000000_metadata.json").write_text(json.dumps(newer))
        service.predict(db, "T.TO", "xgboost", "returns", 1)
    assert served[first["model_path"]].predicted_on is not None
    assert served[newer["model_path"]].predicted_on is not None  # the second call did not reuse the first model
