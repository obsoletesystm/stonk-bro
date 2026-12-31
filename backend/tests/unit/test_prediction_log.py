"""The prediction log: only today's close is logged, the next close fills it in, and the two easy guesses."""
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base, get_db
from app.ml.prediction_service import PredictionService
from app.models.portfolio import Portfolio, PortfolioHolding
from app.models.prediction import PredictionLog
from app.services import prediction_log
from app.tasks import ml_tasks

TODAY = date(2027, 1, 6)


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, [PredictionLog.__table__])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def predicts(**by_symbol):
    """A predictor: each symbol gives (predicted return, session date), or raises what it is given."""
    service = MagicMock()

    def predict(db, symbol):
        got = by_symbol[symbol]
        if isinstance(got, Exception):
            raise got
        return {"prediction": got[0], "session_date": got[1], "model_metadata": {"beats_baseline": False}}

    service.predict.side_effect = predict
    return service


def add(db, predicted, actual=None, symbol="ACME", session=TODAY):
    db.add(PredictionLog(symbol=symbol, session_date=session, predicted=predicted, actual=actual))
    db.commit()


def test_only_todays_close_is_logged_and_only_once(db):
    service = predicts(ACME=(0.01, TODAY), OLD=(0.02, TODAY - timedelta(days=1)), NEW=ValueError("no model"),
                       BAD=RuntimeError("broken"))
    symbols = ["ACME", "OLD", "NEW", "BAD"]
    assert prediction_log.record(db, symbols, service, TODAY) == 1
    assert prediction_log.record(db, symbols, predicts(ACME=(0.5, TODAY), OLD=(0, TODAY - timedelta(days=1)),
                                                       NEW=ValueError(), BAD=ValueError()), TODAY) == 0
    row = db.query(PredictionLog).one()
    assert (row.symbol, row.session_date, row.predicted, row.beats_baseline) == ("ACME", TODAY, 0.01, False)


def test_settle_fills_in_the_next_close_and_waits_when_there_is_none_yet(db):
    day, next_day = TODAY - timedelta(days=2), TODAY - timedelta(days=1)
    add(db, 0.01, session=day)
    add(db, 0.01, symbol="LATE", session=day)
    add(db, 0.01)  # today's: its next close does not exist
    fetcher = MagicMock()
    fetcher.fetch_historical_yfinance.side_effect = lambda symbol, **kw: [
        {"timestamp": f"{day}T00:00:00", "close": 100.0},
    ] + ([{"timestamp": f"{next_day}T00:00:00", "close": 102.0}] if symbol == "ACME" else [])
    assert prediction_log.settle(db, TODAY, fetcher) == 1
    actual = {(r.symbol, r.session_date): r.actual for r in db.query(PredictionLog)}
    assert actual == {("ACME", day): 0.02, ("LATE", day): None, ("ACME", TODAY): None}


def test_the_scorecard_sets_the_model_against_no_change_and_always_up(db):
    add(db, 0.01, 0.02, session=TODAY - timedelta(days=3))    # right
    add(db, 0.01, -0.02, session=TODAY - timedelta(days=2))   # wrong
    add(db, -0.01, 0.0, session=TODAY - timedelta(days=1))    # flat: nobody is right
    add(db, 0.01)                                              # not measured
    add(db, 0.5, 0.5, symbol="OTHR")
    card = prediction_log.scorecard(db, "acme")
    assert (card["logged"], card["measured"]) == (4, 3)
    assert card["direction_right"] == pytest.approx(1 / 3) and card["always_up_right"] == pytest.approx(1 / 3)
    assert card["rmse"] == pytest.approx(((0.01 ** 2 + 0.03 ** 2 + 0.01 ** 2) / 3) ** 0.5)
    assert card["no_change_rmse"] == pytest.approx(((0.02 ** 2 + 0.02 ** 2) / 3) ** 0.5)
    assert prediction_log.scorecard(db)["measured"] == 4


def test_an_empty_scorecard_has_no_shares(db):
    card = prediction_log.scorecard(db, "ACME")
    assert card["logged"] == card["measured"] == 0 and card["rmse"] is None and card["direction_right"] is None


def test_a_prediction_says_which_close_it_was_made_from(tmp_path):
    service = PredictionService(model_dir=str(tmp_path))
    df = pd.DataFrame({"close": [10.0, 11.0], "f": [1.0, 2.0]},
                      index=[datetime(2027, 1, 5, 5, tzinfo=timezone.utc), datetime(2027, 1, 6, 5, tzinfo=timezone.utc)])
    model, scaler = MagicMock(), MagicMock()
    model.predict.return_value = [0.01]
    scaler.transform.return_value = df[["f"]].values
    with patch.object(service.registry, "get_latest_model", return_value={"model_path": "p", "features": ["f"]}), \
         patch.object(service.registry, "load_model", return_value=model), \
         patch.object(service.registry, "load_scaler", return_value=scaler), \
         patch.object(service, "_prepare_features", return_value=df):
        assert service.predict(None, "ACME")["session_date"] == TODAY


def test_todays_half_day_price_is_never_saved_as_the_result(db):
    day = TODAY - timedelta(days=1)
    add(db, 0.01, session=day)
    fetcher = MagicMock()
    fetcher.fetch_historical_yfinance.return_value = [
        {"timestamp": f"{day}T00:00:00", "close": 100.0}, {"timestamp": f"{TODAY}T00:00:00", "close": 90.0}]
    assert prediction_log.settle(db, TODAY, fetcher) == 0 and db.query(PredictionLog).one().actual is None
    assert prediction_log.settle(db, TODAY + timedelta(days=1), fetcher) == 1


def test_the_nightly_task_measures_and_logs_each_held_stock(db):
    Base.metadata.create_all(db.get_bind(), [Portfolio.__table__, PortfolioHolding.__table__])
    db.add_all([Portfolio(id=1, name="a"), Portfolio(id=2, name="b")])
    db.add_all([PortfolioHolding(portfolio_id=i, symbol=s, shares=1, average_cost=1) for i, s in ((1, "ACME"), (2, "ACME"), (1, "ZED"))])
    db.commit()
    day = TODAY - timedelta(days=2)
    add(db, 0.01, session=day)
    history = [{"timestamp": f"{day}T00:00:00", "close": 100.0}, {"timestamp": f"{TODAY - timedelta(days=1)}T00:00:00", "close": 101.0}]
    service = predicts(ACME=(0.02, TODAY), ZED=(0.03, TODAY))
    with patch.object(ml_tasks, "SessionLocal", return_value=db), patch.object(ml_tasks, "today_in_toronto", return_value=TODAY), \
         patch("app.services.prediction_log.DataFetcher") as fetcher, \
         patch("app.ml.prediction_service.PredictionService", return_value=service):
        fetcher.return_value.fetch_historical_yfinance.return_value = history
        assert ml_tasks.log_predictions_task.run() == {"measured": 1, "logged": 2}
    assert [c.args[1] for c in service.predict.call_args_list] == ["ACME", "ZED"]  # once each, however many portfolios


def test_the_scorecard_route_answers_in_its_shape(db):
    add(db, 0.01, 0.02)
    with patch("os.makedirs"):  # importing the routes makes the model folder under /app
        from app.api.v1.endpoints import ml
    app = FastAPI()
    app.include_router(ml.router, prefix="/ml")
    app.dependency_overrides[get_db] = lambda: db
    body = TestClient(app).get("/ml/scorecard", params={"symbol": "acme"}).json()
    assert body["measured"] == 1 and body["direction_right"] == 1.0
    assert set(body) == {"logged", "measured", "direction_right", "always_up_right", "rmse", "no_change_rmse"}


def test_a_database_error_on_one_symbol_does_not_stop_the_next(db):
    def predict(session, symbol):
        if symbol == "BAD":
            session.add(PredictionLog(symbol="BAD"))  # no date or prediction: the flush fails
            session.flush()
        return {"prediction": 0.01, "session_date": TODAY, "model_metadata": {"beats_baseline": True}}

    service = MagicMock()
    service.predict.side_effect = predict
    assert prediction_log.record(db, ["BAD", "ACME"], service, TODAY) == 1
