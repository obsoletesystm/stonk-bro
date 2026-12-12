"""A threshold must make sense for its condition, on create and on update."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import alerts
from app.core.db import Base, get_db
from app.models.alert import Alert, AlertHistory


@pytest.fixture(autouse=True)
def priced(monkeypatch):  # no call to Yahoo: every symbol has a price here
    monkeypatch.setattr(alerts, "require_price", lambda symbol: None)


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[Alert.__table__, AlertHistory.__table__])
    Session = sessionmaker(bind=engine)

    def override():
        with Session() as s:
            yield s

    app = FastAPI()
    app.include_router(alerts.router, prefix="/alerts")
    app.dependency_overrides[get_db] = override
    return TestClient(app)


def create(client, condition, threshold):
    return client.post("/alerts/", json={"symbol": "T.TO", "condition": condition, "threshold_value": threshold})


@pytest.mark.parametrize("condition", ["PRICE_ABOVE", "PRICE_BELOW", "PRICE_CHANGE_PERCENT", "VOLUME_ABOVE",
                                       "SENTIMENT_CHANGE", "NEWS_VOLUME_SPIKE"])
@pytest.mark.parametrize("threshold", [0, -1])
def test_a_zero_or_negative_threshold_is_rejected_for_everything_but_sentiment_levels(client, condition, threshold):
    assert create(client, condition, threshold).status_code == 422


@pytest.mark.parametrize("condition", ["SENTIMENT_ABOVE", "SENTIMENT_BELOW"])
def test_a_sentiment_level_can_be_negative_but_stays_on_the_scale(client, condition):
    assert create(client, condition, -0.5).status_code == 201
    assert create(client, condition, 0).status_code == 201
    assert create(client, condition, 1.5).status_code == 422
    assert create(client, condition, -1.5).status_code == 422


def test_normal_thresholds_are_accepted(client):
    assert create(client, "PRICE_ABOVE", 100).status_code == 201
    assert create(client, "PRICE_CHANGE_PERCENT", 5).status_code == 201


def test_update_checks_the_threshold_against_the_alerts_condition(client):
    price = create(client, "PRICE_ABOVE", 100).json()["id"]
    sentiment = create(client, "SENTIMENT_BELOW", -0.5).json()["id"]
    assert client.put(f"/alerts/{price}", json={"threshold_value": -3}).status_code == 422
    assert client.put(f"/alerts/{price}", json={"threshold_value": 0}).status_code == 422
    assert client.put(f"/alerts/{price}", json={"threshold_value": 120}).json()["threshold_value"] == 120
    # a sentiment level can be moved to another negative value (the old gt=0 check forbade it)
    assert client.put(f"/alerts/{sentiment}", json={"threshold_value": -0.8}).json()["threshold_value"] == -0.8
    assert client.put(f"/alerts/{sentiment}", json={"threshold_value": 2}).status_code == 422


def test_changing_the_condition_rechecks_the_stored_threshold(client):
    sentiment = create(client, "SENTIMENT_BELOW", -0.5).json()["id"]
    assert client.put(f"/alerts/{sentiment}", json={"condition": "PRICE_ABOVE"}).status_code == 422
    assert client.put(f"/alerts/{sentiment}", json={"condition": "PRICE_ABOVE", "threshold_value": 50}).status_code == 200


def test_status_only_updates_and_missing_alerts_still_work(client):
    price = create(client, "PRICE_ABOVE", 100).json()["id"]
    assert client.put(f"/alerts/{price}", json={"status": "disabled"}).json()["status"] == "disabled"
    assert client.put("/alerts/999", json={"status": "disabled"}).status_code == 404
