"""Filtering news by a symbol typed without its suffix."""
from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.models.news import NewsArticle
from app.services.news_service import NewsService


def test_a_bare_symbol_finds_its_listing_and_a_suffixed_one_stays_exact():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[NewsArticle.__table__])
    db = sessionmaker(bind=engine)()
    db.add_all([NewsArticle(article_id=s, source="x", title=s, url="u", published_at=datetime(2026, 1, 1), symbols=[s])
                for s in ("T", "T.TO", "TD.TO")])
    db.commit()

    def found(symbol):
        articles, total = NewsService.get_news(db, symbols=[symbol])
        assert NewsService.get_news_stats(db, symbol)["total_articles"] == total
        return sorted(a.article_id for a in articles)

    assert found("T") == ["T", "T.TO"]
    assert found("T.TO") == ["T.TO"]
    # "My holdings" asks for several at once
    assert NewsService.get_news_stats(db, "T.TO,TD.TO")["total_articles"] == 2
    assert NewsService.get_news(db, symbols=["T.TO", "TD.TO"])[1] == 2


def test_articles_tagged_with_no_stock_are_left_out_of_lists_and_totals():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[NewsArticle.__table__])
    db = sessionmaker(bind=engine)()
    db.add_all([NewsArticle(article_id=a, source="x", title=a, url="u", published_at=datetime(2026, 1, 1),
                            symbols=s, sentiment_label="positive", sentiment_score=0.5)
                for a, s in (("none", []), ("null", None), ("one", ["T"]), ("two", ["T", "X"]))])
    db.commit()

    articles, total = NewsService.get_news(db)
    stats = NewsService.get_news_stats(db)
    assert sorted(a.article_id for a in articles) == ["one", "two"] and total == 2
    assert (stats["total_articles"], stats["with_sentiment"], stats["by_source"], stats["by_sentiment"]) == (2, 2, {"x": 2}, {"positive": 2})
