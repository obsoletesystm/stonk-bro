"""The RSS filter keeps finance items and drops the rest."""
import pytest

from app.services.news_aggregator import NewsAggregatorService

f = NewsAggregatorService()._is_stock_related


@pytest.mark.parametrize("text", [
    "Telus raises its dividend",
    "Shares of Shopify surge after earnings",
    "Markets crashed on Friday",
    "TSX closes higher",
    "S&P 500 hits a record",
    "Analyst upgrades the stock",
    "Why $SHOP is up today",
    "why $shop is up today",
    "Bullish outlook for banks",
    "Stock split announced",
    "Banks surged again",
    "Two upgrades today",
    "Heavy losses reported",
])
def test_finance_items_pass(text):
    assert f(text)


@pytest.mark.parametrize("text", [
    "The cat sat on the mat",
    "How to clean a window in 5 steps",
    "A glossy new recipe for dinner",
    "Bullet points and bearing grease",
    "Local team wins the final",
    "Costs $5 at the door",
    "",
    None,
])
def test_other_items_are_dropped(text):
    assert not f(text)


# --- parse_feed: news about a followed stock is kept even with no finance word in it ---
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.models.alert import Alert, AlertCondition
from app.models.portfolio import Portfolio, PortfolioHolding
from app.models.sentiment import CompanyAlias, ScrapedSource


def feed(*titles):
    items = "".join(f"<item><title>{t}</title><link>https://x/{i}</link><guid>g{i}</guid><description>d</description></item>"
                    for i, t in enumerate(titles))
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>f</title>{items}</channel></rss>'.encode()


def run(titles, db):
    agg = NewsAggregatorService()
    agg.session = MagicMock()
    agg.session.get.return_value = MagicMock(content=feed(*titles))
    with patch("app.services.news_aggregator.save_raw_content", return_value=True) as save, \
         patch("app.services.news_aggregator.time.sleep"):
        stats = agg.parse_feed(db, "https://x/rss", "test")
    return [c.kwargs["title"] for c in save.call_args_list], stats


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[Portfolio.__table__, PortfolioHolding.__table__, Alert.__table__, CompanyAlias.__table__])
    session = sessionmaker(bind=engine)()
    session.add(Portfolio(name="p"))
    session.commit()
    session.add(PortfolioHolding(portfolio_id=1, symbol="XEQT.TO", shares=1, average_cost=1))
    session.add(CompanyAlias(alias="Nvidia", symbol="NVDA", status="approved"))
    session.add(CompanyAlias(alias="Pending Corp", symbol="PEND", status="pending"))
    session.commit()
    yield session
    session.close()


def test_unrelated_items_are_dropped_and_finance_items_kept(db):
    saved, stats = run(["The cat sat on the mat", "TSX closes higher"], db)
    assert saved == ["TSX closes higher"] and stats["articles_filtered"] == 1


def test_news_about_an_approved_company_or_a_holding_is_kept_without_a_finance_word(db):
    saved, _ = run(["Nvidia CEO testifies on Capitol Hill", "XEQT fund hits a record", "Pending Corp opens a bakery"], db)
    assert saved == ["Nvidia CEO testifies on Capitol Hill", "XEQT fund hits a record"]  # a pending alias does not count yet


# --- parse_multiple_feeds: each held or watched symbol gets its own Yahoo feed ---
def test_stored_sources_are_read_with_one_yahoo_feed_per_followed_symbol():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[Portfolio.__table__, PortfolioHolding.__table__, ScrapedSource.__table__, Alert.__table__])
    db = sessionmaker(bind=engine)()
    db.add_all([Portfolio(id=1, name="a"), Portfolio(id=2, name="b"),
                ScrapedSource(source_type="news", identifier="https://x/rss", name="X", is_active=True),
                PortfolioHolding(portfolio_id=1, symbol="T.TO", shares=1, average_cost=1),
                PortfolioHolding(portfolio_id=2, symbol="T.TO", shares=1, average_cost=1),
                Alert(symbol="SHOP.TO", condition=AlertCondition.PRICE_ABOVE, threshold_value=1)])
    db.commit()
    aggregator = NewsAggregatorService()
    with patch.object(aggregator, "parse_feed", return_value={}) as parse:
        aggregator.parse_multiple_feeds(db)
        assert [c.kwargs["feed_url"] for c in parse.call_args_list] == [
            "https://x/rss", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=SHOP.TO&region=CA&lang=en-CA",
            "https://feeds.finance.yahoo.com/rss/2.0/headline?s=T.TO&region=CA&lang=en-CA"]
        parse.reset_mock()
        aggregator.parse_multiple_feeds(db, feeds=[{"url": "https://y/rss", "name": "Y"}])  # asked for: nothing added
        assert [c.kwargs["feed_url"] for c in parse.call_args_list] == ["https://y/rss"]
