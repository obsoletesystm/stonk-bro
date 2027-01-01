"""Triggered alerts as notifications: what is unread, and marking it read."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.v1.endpoints.notifications import ReadUpTo, list_notifications, mark_read
from app.core.db import Base
from app.models.alert import Alert, AlertCondition, AlertHistory
from app.models.news_notice import NewsNotice
from app.models.recommendation import DismissedRecommendation
from app.services.alert_service import AlertService


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (Alert, AlertHistory, NewsNotice, DismissedRecommendation)])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def fire(db, symbol, price):
    alert = Alert(symbol=symbol, condition=AlertCondition.PRICE_ABOVE, threshold_value=10)
    db.add(alert)
    db.commit()
    return AlertService.trigger_alert(db, alert, current_price=price)


def test_new_triggers_are_unread_until_marked_and_newest_is_first(db):
    first = fire(db, "AAA", 11)
    second = fire(db, "BBB", 12)

    listed = list_notifications(limit=1, db=db)
    assert listed["unread_count"] == 2  # counts past the limit
    assert [(n["symbol"], n["condition"], n["threshold"], n["price"]) for n in listed["notifications"]] == [
        ("BBB", "PRICE_ABOVE", 10, 12)]

    # one that arrived after the page loaded stays unread
    mark_read(ReadUpTo(up_to=first.id), db=db)
    listed = list_notifications(limit=20, db=db)
    assert listed["unread_count"] == 1
    assert {n["id"]: n["read_at"] is None for n in listed["notifications"]} == {second.id: True, first.id: False}
