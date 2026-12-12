"""Price alert conditions and the one-fetch-per-symbol check."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.models.alert import Alert, AlertCondition, AlertHistory, AlertStatus
from app.services.alert_service import AlertService

check = AlertService.check_alert_condition


def alert(condition, threshold):
    return SimpleNamespace(condition=condition, threshold_value=threshold)


def test_price_above_and_below_are_strict():
    assert check(alert(AlertCondition.PRICE_ABOVE, 100), 100.01)
    assert not check(alert(AlertCondition.PRICE_ABOVE, 100), 100)
    assert check(alert(AlertCondition.PRICE_BELOW, 100), 99.99)
    assert not check(alert(AlertCondition.PRICE_BELOW, 100), 100)


def test_percent_change_counts_drops_and_needs_a_previous_close():
    a = alert(AlertCondition.PRICE_CHANGE_PERCENT, 5)
    assert check(a, 94, prev_close=100)        # -6%
    assert check(a, 106, prev_close=100)       # +6%
    assert not check(a, 103, prev_close=100)   # +3%
    assert not check(a, 94)                    # no previous close: cannot tell
    assert not check(a, 94, prev_close=0)      # no divide by zero


def test_volume_needs_volume_data():
    a = alert(AlertCondition.VOLUME_ABOVE, 1_000_000)
    assert check(a, 10, volume=1_000_001)
    assert not check(a, 10, volume=1_000_000)
    assert not check(a, 10)


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[Alert.__table__, AlertHistory.__table__])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def test_symbol_is_fetched_once_and_alerts_fire_once(db):
    db.add_all([
        Alert(symbol="AAPL", condition=AlertCondition.PRICE_ABOVE, threshold_value=100),      # fires
        Alert(symbol="AAPL", condition=AlertCondition.PRICE_ABOVE, threshold_value=500),      # does not
        Alert(symbol="AAPL", condition=AlertCondition.PRICE_CHANGE_PERCENT, threshold_value=5),  # +10% fires
    ])
    db.commit()
    ticker = MagicMock()
    closes = [110.0 / 1.1, 110.0]
    ticker.history.return_value = pd.DataFrame(
        {"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": [5, 6]})
    with patch("app.services.alert_service.yf.Ticker", return_value=ticker) as make_ticker:
        first = AlertService.check_all_active_alerts(db, include_news=False)
        second = AlertService.check_all_active_alerts(db, include_news=False)

    assert make_ticker.call_count == 2  # once per run, not once per alert
    assert sorted(t["threshold"] for t in first) == [5, 100]
    assert second == []  # triggered alerts are not checked again
    assert db.query(Alert).filter(Alert.status == AlertStatus.TRIGGERED).count() == 2
    assert db.query(AlertHistory).count() == 2
