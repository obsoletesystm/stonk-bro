"""NewsAPI delivers articles a day late: daily history and sentiment alerts must still see them."""
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.models.alert import Alert, AlertCondition, AlertHistory
from app.models.news import NewsArticle, SentimentHistory
from app.models.portfolio import Portfolio, PortfolioHolding
from app.services.news_alert_service import NewsAlertService
from app.tasks import news_tasks


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[m.__table__ for m in
                             (Alert, AlertHistory, NewsArticle, SentimentHistory, Portfolio, PortfolioHolding)])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def article(db, hours_old, symbol="T.TO", score=0.8):
    db.add(NewsArticle(article_id=f"{symbol}-{hours_old}", source="newsapi", title="t", url="https://x",
                       published_at=datetime.now() - timedelta(hours=hours_old), symbols=[symbol],
                       sentiment_score=score, sentiment_label="positive"))
    db.commit()


def test_late_articles_reach_history_for_alerted_symbols_that_are_not_held(db):
    db.add(Alert(symbol="T.TO", condition=AlertCondition.NEWS_VOLUME_SPIKE, threshold_value=2.0))
    article(db, 72)
    article(db, 24 * 20)  # older than the days recomputed
    with patch.object(news_tasks, "SessionLocal", return_value=db):
        news_tasks.update_sentiment_history_task.run()
    (row,) = db.query(SentimentHistory).all()
    assert (row.symbol, row.total_articles) == ("T.TO", 1)
    assert row.date.date() == (datetime.now() - timedelta(hours=72)).date()


def test_history_reaches_back_far_enough_for_the_volume_spike_baseline(db):
    db.add(Alert(symbol="T.TO", condition=AlertCondition.NEWS_VOLUME_SPIKE, threshold_value=2.0))
    article(db, 24 * 9)  # the oldest of the 7 days before the 2 day alert window
    with patch.object(news_tasks, "SessionLocal", return_value=db):
        news_tasks.update_sentiment_history_task.run()
    assert [r.total_articles for r in db.query(SentimentHistory)] == [1]


def test_a_sentiment_alert_sees_an_article_that_arrived_over_a_day_old(db):
    db.add(Alert(symbol="T.TO", condition=AlertCondition.SENTIMENT_ABOVE, threshold_value=0.5))
    article(db, 30)
    assert [t["article_count"] for t in NewsAlertService.check_all_news_alerts(db)] == [1]
