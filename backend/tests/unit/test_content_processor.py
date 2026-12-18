"""Ollama content processing: symbol detection, scoring, and failure handling."""
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
import requests
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.models.alert import Alert
from app.models.news import NewsArticle
from app.models.portfolio import Portfolio, PortfolioHolding
from app.models.sentiment import CompanyAlias, ContentStockMention, RawContent, Stock
from app.services.content_processor import extract_symbols, process_unprocessed


@compiles(BigInteger, "sqlite")
def _bigint_as_integer(type_, compiler, **kw):
    return "INTEGER"  # SQLite only autoincrements INTEGER primary keys


def test_cashtag_always_counts_bare_ticker_only_if_known():
    found = extract_symbols("$TSLA and MSFT and CEO said THE", {"MSFT"})
    assert found == {"TSLA": "cashtag", "MSFT": "ticker"}


def test_price_and_lowercase_are_not_cashtags():
    assert extract_symbols("costs $5 or $aapl, US$ABC", set()) == {}


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    tables = [m.__table__ for m in (Portfolio, PortfolioHolding, Alert, RawContent, Stock, ContentStockMention, CompanyAlias, NewsArticle)]
    Base.metadata.create_all(engine, tables=tables)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def add_row(db, content, minutes_ago=0, title=None):
    row = RawContent(
        source="reddit", source_id=f"id{db.query(RawContent).count()}", content=content, title=title,
        collected_at=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago), processed=False,
    )
    db.add(row)
    db.commit()
    return row


def analyzer(*results):
    a = MagicMock()
    a.analyze_text.side_effect = list(results)
    return a


GOOD = {"label": "positive", "score": 0.9, "confidence": 0.9, "normalized_score": 0.9}


def test_row_with_stock_is_scored_and_linked(db):
    row = add_row(db, "$AAPL looks strong")
    stats = process_unprocessed(db, analyzer(GOOD))
    db.refresh(row)
    assert (row.processed, row.sentiment_label, row.sentiment_score) == (True, "positive", 0.9)
    assert db.query(Stock).one().symbol == "AAPL"
    assert db.query(ContentStockMention).one().content_id == row.id
    assert stats["scored"] == 1


def test_row_without_stock_skips_ollama(db):
    row = add_row(db, "nice weather today")
    a = analyzer()
    process_unprocessed(db, a)
    db.refresh(row)
    assert row.processed and row.sentiment_label is None
    a.analyze_text.assert_not_called()


def test_ollama_down_saves_earlier_rows_and_leaves_failed_one(db):
    newer = add_row(db, "$AAPL up", minutes_ago=1)
    older = add_row(db, "$MSFT up", minutes_ago=5)
    with pytest.raises(requests.ConnectionError):
        process_unprocessed(db, analyzer(GOOD, requests.ConnectionError("down")))
    db.refresh(newer)
    db.refresh(older)
    assert newer.processed is True
    assert older.processed is False


def test_bad_answer_marks_row_processed_without_sentiment(db):
    row = add_row(db, "$AAPL up")
    stats = process_unprocessed(db, analyzer(ValueError("unknown label")))
    db.refresh(row)
    assert row.processed and row.sentiment_label is None
    assert stats["bad_answer"] == 1


def test_known_holding_symbol_matches_without_dollar_sign(db):
    db.add(Portfolio(name="p"))
    db.commit()
    db.add(PortfolioHolding(portfolio_id=1, symbol="SHOP", shares=1, average_cost=1))
    db.commit()
    row = add_row(db, "SHOP surges after earnings")
    process_unprocessed(db, analyzer(GOOD))
    db.refresh(row)
    assert row.sentiment_label == "positive"


def test_symbol_only_seen_as_cashtag_does_not_match_bare_words(db):
    add_row(db, "$AI is a meme")
    process_unprocessed(db, analyzer(GOOD))
    assert db.query(Stock).filter(Stock.symbol == "AI").count() == 1  # the cashtag created it
    row = add_row(db, "AI chip stocks surge")
    a = analyzer()
    process_unprocessed(db, a)
    db.refresh(row)
    assert row.sentiment_label is None
    a.analyze_text.assert_not_called()


def add_news(db, content, url="https://example.com/a"):
    row = RawContent(
        source="news", source_id=f"n{db.query(RawContent).count()}", title="Apple soars", content=content,
        url=url, collected_at=datetime.now(timezone.utc), processed=False,
    )
    db.add(row)
    db.commit()
    return row


def test_news_about_a_stock_is_published_for_the_news_page(db):
    add_news(db, "$AAPL beat estimates")
    stats = process_unprocessed(db, analyzer(GOOD))
    assert stats["published"] == 1
    article = db.query(NewsArticle).one()
    assert (article.title, article.symbols, article.sentiment_label) == ("Apple soars", ["AAPL"], "positive")
    assert process_unprocessed(db, analyzer())["published"] == 0  # not published twice


def test_news_without_a_stock_or_url_is_not_published(db):
    add_news(db, "Weather is nice")
    add_news(db, "$AAPL again", url=None)
    stats = process_unprocessed(db, analyzer(GOOD))
    assert stats["published"] == 0
    assert db.query(NewsArticle).count() == 0


def test_reddit_posts_are_not_published_as_news(db):
    add_row(db, "$AAPL looks strong")
    assert process_unprocessed(db, analyzer(GOOD))["published"] == 0


def test_a_suffixed_symbol_matches_the_name_news_uses():
    assert extract_symbols("XEQT hits a record high", {"XEQT.TO"}) == {"XEQT.TO": "ticker"}
    assert extract_symbols("Why XEQT.TO and XEQT agree", {"XEQT.TO"}) == {"XEQT.TO": "ticker"}  # once, not twice
    # a cashtag stops at the dot and still creates its own symbol, as before; the holding is linked as well
    assert extract_symbols("$XEQT.TO", {"XEQT.TO"}) == {"XEQT": "cashtag", "XEQT.TO": "ticker"}


def test_a_short_base_or_the_exchange_suffix_alone_matches_nothing():
    assert extract_symbols("T and TO and RY and SHOP", {"T.TO", "RY.TO"}) == {}
    assert extract_symbols("SHOP surges", {"SHOP.TO"}) == {"SHOP.TO": "ticker"}  # 4 letters is enough


def test_a_base_that_is_itself_a_known_symbol_keeps_its_own_match():
    assert extract_symbols("SHOP and SHOP.TO news", {"SHOP", "SHOP.TO"}) == {"SHOP": "ticker"}


def test_news_about_a_suffixed_holding_is_scored_and_linked(db):
    db.add(Portfolio(name="p"))
    db.commit()
    db.add(PortfolioHolding(portfolio_id=1, symbol="XEQT.TO", shares=1, average_cost=1))
    db.commit()
    row = add_row(db, "XEQT fund hits a record high")
    process_unprocessed(db, analyzer(GOOD))
    db.refresh(row)
    assert row.sentiment_label == "positive"
    assert db.query(Stock).filter(Stock.symbol == "XEQT.TO").count() == 1


def test_a_cashtag_stays_a_cashtag_when_the_bare_ticker_is_also_there():
    assert extract_symbols("$MSFT beats, MSFT up", {"MSFT"}) == {"MSFT": "cashtag"}


def test_ticker_base_is_the_news_name_of_a_suffixed_listing_of_four_or_more_letters():
    from app.services.company_linker import ticker_base
    assert ticker_base("xeqt.to") == "XEQT"
    assert [ticker_base(s) for s in ("AAPL", "T.TO", "RY.TO", "BRK.B")] == [None, None, None, None]


def test_a_cashtag_in_one_row_does_not_turn_a_plain_word_in_a_later_row_into_a_stock(db):
    add_row(db, "AI chip stocks surge")   # older, processed second
    add_row(db, "$AI is a meme")          # newest first: processed first, in the same batch
    a = analyzer(GOOD)
    process_unprocessed(db, a)
    assert a.analyze_text.call_count == 1  # only the cashtag row was scored
    assert db.query(ContentStockMention).count() == 1


def add_source_row(db, source, content, title=None):
    row = RawContent(source=source, source_id=f"id{db.query(RawContent).count()}", content=content, title=title,
                     collected_at=datetime.now(timezone.utc), processed=False)
    db.add(row)
    db.commit()
    return row


def test_news_naming_a_stock_only_deep_in_the_body_is_not_linked(db):
    body = "Broadcom shares rose after earnings. " + "More about chips. " * 30 + "Analysts also watch $GOOG."
    row = add_source_row(db, "news", body, title="What is going on with Broadcom stock")
    a = analyzer()
    stats = process_unprocessed(db, a)
    db.refresh(row)
    assert db.query(ContentStockMention).count() == 0 and row.sentiment_label is None
    assert stats["no_stock"] == 1 and stats["scored"] == 0
    a.analyze_text.assert_not_called()


def test_news_naming_a_stock_in_the_title_or_the_opening_is_linked(db):
    add_source_row(db, "news", "Chips rally on a strong week. " * 20, title="$AAPL jumps")
    add_source_row(db, "news", "$MSFT leads the rally. " + "More about chips. " * 30)
    stats = process_unprocessed(db, analyzer(GOOD, GOOD))
    assert sorted(s.symbol for s in db.query(Stock)) == ["AAPL", "MSFT"] and stats["scored"] == 2


def test_a_reddit_post_is_linked_by_a_cashtag_anywhere(db):
    row = add_source_row(db, "reddit", "Long story. " * 60 + "Buying $TSLA.")
    process_unprocessed(db, analyzer(GOOD))
    assert db.query(Stock).one().symbol == "TSLA" and db.query(ContentStockMention).one().content_id == row.id


def test_news_naming_a_skipped_company_gets_no_company_name_call_and_other_news_still_does(db):
    import re
    for i, title in enumerate(["Stallion Uranium closes placement", "Acme Mining opens a mine"]):
        db.add(RawContent(source="news", source_id=f"n{i}", title=title, content="text", processed=False,
                          collected_at=datetime.now(timezone.utc) - timedelta(minutes=i)))
    db.commit()
    a = MagicMock()
    a.extract_companies.return_value = []
    process_unprocessed(db, a, skip_names=re.compile(r"(?<!\w)Stallion Uranium(?!\w)", re.I))
    assert [c.args[0].splitlines()[0] for c in a.extract_companies.call_args_list] == ["Acme Mining opens a mine"]
