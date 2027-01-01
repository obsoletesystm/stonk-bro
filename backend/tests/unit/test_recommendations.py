"""Suggested alerts: each rule, and what hides a suggestion."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.models.alert import Alert, AlertCondition as C, AlertStatus
from app.models.news import NewsArticle, SentimentHistory
from app.models.portfolio import Portfolio, PortfolioHolding
from app.models.recommendation import DismissedRecommendation
from app.models.stock import StockQuote
from app.services.recommendations import dismiss, recommend

NOW = datetime.now()


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[m.__table__ for m in (
        Alert, NewsArticle, SentimentHistory, Portfolio, PortfolioHolding, DismissedRecommendation, StockQuote)])
    session = sessionmaker(bind=engine)()
    session.add(Portfolio(id=1, name="p"))
    yield session
    session.close()


def hold(db, cost, closes, volume=1000):
    """A holding of AAA with one daily row per close, the last one yesterday"""
    db.add(PortfolioHolding(portfolio_id=1, symbol="AAA", shares=10, average_cost=cost))
    for age, close in zip(range(len(closes), 0, -1), closes):
        db.add(StockQuote(symbol="AAA", timestamp=NOW - timedelta(days=age), open=close, high=close, low=close,
                          close=close, volume=volume))
    db.commit()


def thresholds(db):
    return {r["condition"]: r["threshold"] for r in recommend(db)}


# a year of quiet days between 90 and 110, ending at 100
YEAR = [90, 110] + [100, 100.5] * 120 + [100]


def test_price_move_and_volume_rules(db):
    hold(db, cost=100, closes=YEAR)
    assert thresholds(db) == {
        C.PRICE_BELOW: 90,  # the year's low and 10% under cost agree here
        C.PRICE_ABOVE: 110,
        C.PRICE_CHANGE_PERCENT: 3.0,  # quiet stock: the floor
        C.VOLUME_ABOVE: 3000,
    }


def test_of_two_price_below_rules_the_nearer_wins(db):
    hold(db, cost=105, closes=YEAR)
    below = next(r for r in recommend(db) if r["condition"] == C.PRICE_BELOW)
    assert (below["threshold"], below["reason"]) == (94.5, "10% under what you paid")


def test_too_little_or_old_history_says_less(db):
    hold(db, cost=100, closes=[100] * 20)
    assert thresholds(db) == {C.PRICE_BELOW: 90}  # cost needs no history; a "year's low" does

    for row in db.query(StockQuote).all():
        row.timestamp -= timedelta(days=30)
    assert recommend(db) == []  # prices a month old say nothing about now


def test_a_condition_already_true_is_not_offered(db):
    hold(db, cost=200, closes=YEAR[:-1] + [80])  # under cost less 10%, and a new low after a 20% day
    assert set(thresholds(db)) == {C.PRICE_ABOVE, C.VOLUME_ABOVE}


def test_existing_alerts_and_dismissals_hide_a_suggestion(db):
    hold(db, cost=100, closes=YEAR)
    db.add(Alert(symbol="AAA", condition=C.PRICE_ABOVE, threshold_value=1, status=AlertStatus.DISABLED))
    db.add(Alert(symbol="AAA", condition=C.VOLUME_ABOVE, threshold_value=1, status=AlertStatus.TRIGGERED,
                 triggered_at=NOW - timedelta(days=13)))
    db.add(Alert(symbol="AAA", condition=C.PRICE_CHANGE_PERCENT, threshold_value=1, status=AlertStatus.TRIGGERED,
                 triggered_at=NOW - timedelta(days=15)))
    db.commit()
    assert set(thresholds(db)) == {C.PRICE_BELOW, C.PRICE_CHANGE_PERCENT}

    dismiss(db, "aaa", C.PRICE_BELOW)
    dismiss(db, "AAA", C.PRICE_BELOW)  # twice is not an error
    assert set(thresholds(db)) == {C.PRICE_CHANGE_PERCENT}

    db.query(DismissedRecommendation).update({DismissedRecommendation.dismissed_at: NOW - timedelta(days=91)})
    assert C.PRICE_BELOW in thresholds(db)


def article(db, n, days_ago, score):
    db.add(NewsArticle(article_id=str(n), source="rss", title="t", url="u", symbols=["AAA"], sentiment_score=score,
                       sentiment_label="neutral", published_at=NOW - timedelta(days=days_ago)))


def test_news_rules_need_enough_news(db):
    hold(db, cost=100, closes=[100] * 20)
    for n in range(4):
        article(db, n, 1, 0.1)
    db.commit()
    assert set(thresholds(db)) == {C.PRICE_BELOW}  # 4 articles, no daily history

    article(db, 5, 3, 0.1)
    today = NOW.replace(hour=0, minute=0, second=0, microsecond=0)
    for age in (4, 5, 6):
        db.add(SentimentHistory(symbol="AAA", date=today - timedelta(days=age), avg_sentiment=0.1, total_articles=7))
    db.commit()
    assert set(thresholds(db)) == {C.PRICE_BELOW, C.SENTIMENT_BELOW, C.NEWS_VOLUME_SPIKE}

    for n in range(10, 20):  # now the news is both bad and busy: nothing left to warn of
        article(db, n, 1, -0.9)
    db.commit()
    assert set(thresholds(db)) == {C.PRICE_BELOW}


def test_a_quiet_stock_gets_no_news_spike(db):
    hold(db, cost=100, closes=[100] * 20)
    today = NOW.replace(hour=0, minute=0, second=0, microsecond=0)
    for age in (4, 5, 6):  # 6 articles in a week: under one a day, so 2 in a day would be a "spike"
        db.add(SentimentHistory(symbol="AAA", date=today - timedelta(days=age), total_articles=2))
    db.commit()
    assert C.NEWS_VOLUME_SPIKE not in thresholds(db)

    db.add(SentimentHistory(symbol="AAA", date=today - timedelta(days=7), total_articles=1))  # 7 in 7 days
    db.commit()
    assert C.NEWS_VOLUME_SPIKE in thresholds(db)


def test_cost_is_averaged_by_shares_across_portfolios(db):
    hold(db, cost=100, closes=[100] * 20)  # 10 shares at 100
    db.add(Portfolio(id=2, name="q"))
    db.add(PortfolioHolding(portfolio_id=2, symbol="AAA", shares=30, average_cost=104))
    db.commit()
    assert thresholds(db)[C.PRICE_BELOW] == 92.7  # 10% under 103, not under the plain average of 102


def test_a_few_huge_days_do_not_inflate_the_unusual_move(db):
    closes = [100, 102] * 30 + [100]  # about 2% a day
    for jump in (45, 55):  # and two days near +20%
        closes[jump:] = [c * 1.2 for c in closes[jump:]]
    hold(db, cost=50, closes=closes)
    assert thresholds(db)[C.PRICE_CHANGE_PERCENT] == 7.3  # 2.5 typical deviations of about 2%
