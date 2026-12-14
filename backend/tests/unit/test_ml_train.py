"""Training is queued, not run inside the request, and its state can be read back."""
import sys
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.celery_app import SLOW_TASKS, celery_app
from app.tasks import ml_tasks

try:
    from app.api.v1.endpoints import ml
except ImportError:  # no xgboost outside the image: stub the model code while importing, which these tests never run
    with patch.dict(sys.modules, {n: MagicMock() for n in ("app.ml.prediction_service", "app.ml.backtest", "app.ml.features")}):
        from app.api.v1.endpoints import ml


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(ml.router, prefix="/ml")
    return TestClient(app)


def test_train_queues_a_job_and_returns_at_once(client):
    with patch.object(ml, "train_model_task") as task:
        task.delay.return_value = MagicMock(id="abc")
        r = client.post("/ml/aapl/train", json={"symbol": "aapl", "model_type": "xgboost", "horizon": 5, "days": 300})
    assert r.status_code == 202
    assert r.json() == {"task_id": "abc", "symbol": "AAPL", "status": "queued", "message": "Training queued for AAPL"}
    task.delay.assert_called_once_with("AAPL", "xgboost", "returns", 5, 300)


def test_train_rejects_a_bad_request_without_queueing(client):
    with patch.object(ml, "train_model_task") as task:
        r = client.post("/ml/AAPL/train", json={"symbol": "AAPL", "model_type": "forest"})
    assert r.status_code == 422
    task.delay.assert_not_called()


@pytest.mark.parametrize("state,result,expected", [
    ("PENDING", None, {"status": "queued"}),
    ("STARTED", None, {"status": "running"}),
    ("SUCCESS", {"symbol": "AAPL", "n_features": 77}, {"status": "success", "result": {"symbol": "AAPL", "n_features": 77}}),
    ("SUCCESS", {"status": "failed", "error": "No data available for ZZZ"}, {"status": "failed", "error": "No data available for ZZZ"}),
    ("FAILURE", RuntimeError("out of memory"), {"status": "failed", "error": "out of memory"}),
])
def test_status_maps_the_task_state(client, state, result, expected):
    with patch.object(ml, "AsyncResult", return_value=MagicMock(state=state, result=result)):
        body = client.get("/ml/train/abc").json()
    assert {k: v for k, v in body.items() if v is not None and k != "task_id"} == expected


def test_training_runs_on_the_slow_queue():
    assert "app.tasks.ml_tasks.train_model_task" in SLOW_TASKS
    assert "app.tasks.ml_tasks.train_model_task" in celery_app.tasks
    assert celery_app.amqp.router.route({}, "app.tasks.ml_tasks.train_model_task")["queue"].name == "slow"


def test_the_task_closes_its_session_and_reports_a_symbol_with_no_data():
    trainer = MagicMock()
    trainer.train_model.side_effect = ValueError("No data available for ZZZ")
    with patch.dict(sys.modules, {"app.ml.trainer": MagicMock(ModelTrainer=lambda: trainer)}), \
         patch.object(ml_tasks, "SessionLocal") as session:
        out = ml_tasks.train_model_task.run("ZZZ", "xgboost", "returns", 1, 500)
    assert out == {"status": "failed", "error": "No data available for ZZZ"}
    session.return_value.close.assert_called_once()
