"""News alert rules: when sentiment and news volume alerts fire, and that each fires once."""
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.models.alert import Alert, AlertCondition, AlertHistory, AlertStatus
from app.models.news import SentimentHistory
from app.services.news_alert_service import NewsAlertService

check = NewsAlertService.check_sentiment_condition


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[Alert.__table__, AlertHistory.__table__, SentimentHistory.__table__])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def alert(db, condition, threshold, symbol="T.TO"):
    a = Alert(symbol=symbol, condition=condition, threshold_value=threshold)
    db.add(a)
    db.commit()
    return a


def history(db, days_ago, avg=None, total=None, symbol="T.TO"):
    db.add(SentimentHistory(symbol=symbol, date=datetime.now() - timedelta(days=days_ago), avg_sentiment=avg, total_articles=total))
    db.commit()


def test_sentiment_above_and_below_are_strict(db):
    above = alert(db, AlertCondition.SENTIMENT_ABOVE, 0.5)
    below = alert(db, AlertCondition.SENTIMENT_BELOW, -0.5)
    assert check(db, above, 0.51, 3) and not check(db, above, 0.5, 3)
    assert check(db, below, -0.51, 3) and not check(db, below, -0.5, 3)


def test_sentiment_change_compares_with_the_newest_day_before_the_window(db):
    a = alert(db, AlertCondition.SENTIMENT_CHANGE, 0.3)
    assert not check(db, a, 0.9, 5)  # no history yet: nothing to compare with
    history(db, 1, avg=0.9)
    assert not check(db, a, 0.1, 5)  # yesterday is part of the current figure, not something to compare with
    history(db, 6, avg=-1.0)         # older than the row below, so not used
    history(db, 3, avg=0.5)
    assert check(db, a, 0.85, 5)     # +0.35
    assert check(db, a, 0.15, 5)     # -0.35: a drop counts too
    assert not check(db, a, 0.6, 5)  # +0.1


def test_sentiment_change_ignores_a_day_with_no_average(db):
    a = alert(db, AlertCondition.SENTIMENT_CHANGE, 0.3)
    history(db, 3, avg=None)
    assert not check(db, a, 0.9, 5)


def test_volume_spike_needs_three_days_of_baseline(db):
    a = alert(db, AlertCondition.NEWS_VOLUME_SPIKE, 2.0)
    history(db, 1, total=10)
    history(db, 2, total=10)
    assert not check(db, a, 100, 100)  # two days is not a baseline
    history(db, 3, total=10)
    assert check(db, a, 40, 40)        # 40 in the two day window is exactly 2x the 10 a day average
    assert not check(db, a, 39, 39)


def test_volume_spike_ignores_days_older_than_a_week(db):
    a = alert(db, AlertCondition.NEWS_VOLUME_SPIKE, 2.0)
    for d in (1, 2, 3):
        history(db, d, total=10)
    history(db, 30, total=1000)  # too old to count
    assert check(db, a, 40, 40)


def summary(avg, total):
    return patch("app.services.news_alert_service.NewsService.get_sentiment_summary",
                 return_value={"avg_sentiment": avg, "total_articles": total})


def recent():
    return patch("app.services.news_alert_service.NewsService.get_recent_news", return_value=[])


def test_a_met_alert_triggers_once_and_is_recorded(db):
    a = alert(db, AlertCondition.SENTIMENT_ABOVE, 0.5)
    with summary(0.7, 4), recent():
        first = NewsAlertService.check_news_alerts_for_symbol(db, "t.to")
        second = NewsAlertService.check_news_alerts_for_symbol(db, "t.to")
    assert [t["alert_id"] for t in first] == [a.id] and second == []
    assert first[0]["current_sentiment"] == 0.7 and first[0]["article_count"] == 4
    db.refresh(a)
    assert a.status == AlertStatus.TRIGGERED and a.triggered_at is not None
    row = db.query(AlertHistory).one()
    assert (row.sentiment_at_trigger, row.articles_count, row.price_at_trigger) == (0.7, 4, None)


def test_no_recent_articles_means_no_check(db):
    a = alert(db, AlertCondition.SENTIMENT_BELOW, 0.5)  # 0.0 would be below 0.5 if it were checked
    with summary(0.0, 0), recent():
        assert NewsAlertService.check_news_alerts_for_symbol(db, "T.TO") == []
    db.refresh(a)
    assert a.status == AlertStatus.ACTIVE


def test_disabled_and_other_symbol_alerts_are_left_alone(db):
    disabled = alert(db, AlertCondition.SENTIMENT_ABOVE, 0.1)
    disabled.status = AlertStatus.DISABLED
    other = alert(db, AlertCondition.SENTIMENT_ABOVE, 0.1, symbol="XEQT.TO")
    db.commit()
    with summary(0.9, 5), recent():
        assert NewsAlertService.check_news_alerts_for_symbol(db, "T.TO") == []
    db.refresh(disabled)
    db.refresh(other)
    assert (disabled.status, other.status) == (AlertStatus.DISABLED, AlertStatus.ACTIVE)


def test_check_all_visits_each_symbol_with_an_active_news_alert(db):
    alert(db, AlertCondition.SENTIMENT_ABOVE, 0.1, symbol="T.TO")
    alert(db, AlertCondition.SENTIMENT_ABOVE, 0.1, symbol="XEQT.TO")
    alert(db, AlertCondition.PRICE_ABOVE, 1, symbol="AAPL")  # a price alert: not news
    with summary(0.9, 5), recent():
        out = NewsAlertService.check_all_news_alerts(db)
    assert sorted(t["symbol"] for t in out) == ["T.TO", "XEQT.TO"]
