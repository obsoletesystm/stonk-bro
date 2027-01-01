"""Notices for stocks you do not hold that start trending in the news."""
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.v1.endpoints.notifications import MuteStock, ReadUpTo, list_notifications, mark_read, mute_stock, unmute_stock
from app.core.db import Base
from app.models.alert import Alert, AlertCondition, AlertHistory
from app.models.news import NewsArticle
from app.models.news_notice import NewsNotice
from app.models.portfolio import Portfolio, PortfolioHolding
from app.models.recommendation import DismissedRecommendation
from app.models.sentiment import Stock
from app.services.alert_service import AlertService
from app.services.news_notices import raise_notices
from app.tasks.alert_tasks import check_news_alerts_task

NOW = datetime.utcnow()


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (
        Alert, AlertHistory, NewsArticle, NewsNotice, Portfolio, PortfolioHolding, DismissedRecommendation, Stock)])
    session = sessionmaker(bind=engine)()
    with patch("app.api.v1.endpoints.notifications.trending_digest.read", return_value={}):
        yield session
    session.close()


def trend(db, symbol, recent=4):
    """`recent` articles today, and one old enough to show the stock is not newly matched"""
    ages = [timedelta(hours=n + 1) for n in range(recent)] + [timedelta(days=10)]
    for n, age in enumerate(ages):
        db.add(NewsArticle(article_id=f"{symbol}{n}", source="rss", title=f"{symbol} story {n}", url="u",
                           symbols=[symbol], published_at=NOW - age))
    db.commit()


def test_one_notice_a_week_for_a_stock_you_do_not_hold(db):
    trend(db, "NEW")
    assert raise_notices(db) == 1
    assert db.query(NewsNotice).one().message == "NEW is in the news: 4 articles in 2 days, usually under 1."
    assert raise_notices(db) == 0

    db.query(NewsNotice).update({NewsNotice.created_at: NOW - timedelta(days=8)})
    assert raise_notices(db) == 1


def test_held_alerted_and_muted_stocks_raise_none(db):
    for symbol in ("HELD", "ALRT", "MUTE"):
        trend(db, symbol)
    db.add(Portfolio(id=1, name="p"))
    db.add(PortfolioHolding(portfolio_id=1, symbol="HELD", shares=1, average_cost=1))
    db.add(Alert(symbol="ALRT", condition=AlertCondition.NEWS_VOLUME_SPIKE, threshold_value=3))
    db.commit()
    mute_stock(MuteStock(symbol="mute"), db=db)
    assert raise_notices(db) == 0


def test_no_more_than_three_a_day_strongest_first(db):
    for symbol, recent in (("AA", 3), ("BB", 6), ("CC", 5), ("DD", 4)):
        trend(db, symbol, recent)
    assert raise_notices(db) == 3
    assert {n.symbol for n in db.query(NewsNotice)} == {"BB", "CC", "DD"}
    assert raise_notices(db) == 0  # the day's limit, not just this run's


def test_both_kinds_are_listed_counted_and_marked_read(db):
    alert = Alert(symbol="AAA", condition=AlertCondition.PRICE_ABOVE, threshold_value=1)
    db.add(alert)
    db.commit()
    AlertService.trigger_alert(db, alert, current_price=2)
    trend(db, "NEW")
    raise_notices(db)

    listed = list_notifications(limit=1, db=db)  # the limit is for each kind, so neither hides the other
    assert listed["unread_count"] == 2
    assert {n["kind"] for n in listed["notifications"]} == {"alert", "news"}

    ids = {n["kind"]: n["id"] for n in listed["notifications"]}
    mark_read(ReadUpTo(news_up_to=ids["news"]), db=db)
    assert list_notifications(limit=20, db=db)["unread_count"] == 1
    mark_read(ReadUpTo(up_to=ids["alert"]), db=db)
    assert list_notifications(limit=20, db=db)["unread_count"] == 0


def test_only_a_fresh_notice_shows_the_digest(db):
    trend(db, "NEW")
    raise_notices(db)
    stored = {"NEW": {"text": "why"}}
    with patch("app.api.v1.endpoints.notifications.trending_digest.read", return_value=stored):
        assert list_notifications(limit=20, db=db)["notifications"][0]["digest"] == "why"
        db.query(NewsNotice).update({NewsNotice.created_at: NOW - timedelta(days=3)})
        # the stored digest is rewritten as news arrives: it no longer describes this notice
        assert list_notifications(limit=20, db=db)["notifications"][0]["digest"] is None


@pytest.mark.parametrize("notices", [None, RuntimeError("boom")])
def test_the_news_check_raises_notices_and_survives_their_failure(notices):
    with patch("app.tasks.alert_tasks.SessionLocal"), \
            patch("app.services.news_alert_service.NewsAlertService.check_all_news_alerts", return_value=[]), \
            patch("app.tasks.alert_tasks.raise_notices", return_value=1, side_effect=notices) as raised:
        result = check_news_alerts_task.run()
    check_news_alerts_task._db = None
    assert raised.call_count == 1
    assert result["status"] == "success"


def test_a_muted_stock_can_be_unmuted(db):
    trend(db, "NEW")
    mute_stock(MuteStock(symbol="NEW"), db=db)
    unmute_stock("new", db=db)
    unmute_stock("NEW", db=db)  # twice is not an error
    assert raise_notices(db) == 1
