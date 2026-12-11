"""News fetching never invents articles: with no NewsAPI key it does nothing."""
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import news
from app.tasks import news_tasks


def test_scheduled_news_task_skips_without_an_api_key():
    with patch.object(news_tasks.settings, "NEWS_API_KEY", None), \
         patch.object(news_tasks, "SessionLocal") as session, \
         patch.object(news_tasks, "NewsFetcher") as fetcher:
        result = news_tasks.fetch_news_task.run(symbols=["AAPL"])
    assert result["status"] == "skipped"
    fetcher.assert_not_called()
    session.return_value.close.assert_called_once()


def test_scheduled_news_task_uses_newsapi_with_a_key():
    fetcher = MagicMock()
    fetcher.fetch_from_newsapi.return_value = [{"title": "real"}]
    fetcher.save_articles_with_sentiment.return_value = 1
    with patch.object(news_tasks.settings, "NEWS_API_KEY", "key"), \
         patch.object(news_tasks, "SessionLocal"), \
         patch.object(news_tasks, "NewsFetcher", return_value=fetcher), \
         patch.object(news_tasks, "score_news_task"):
        result = news_tasks.fetch_news_task.run(symbols=["AAPL"], days=2)
    fetcher.fetch_from_newsapi.assert_called_once_with(symbols=["AAPL"], days=2)
    assert (result["status"], result["articles_saved"]) == ("success", 1)


def test_fetch_endpoint_is_503_without_an_api_key():
    app = FastAPI()
    app.include_router(news.router, prefix="/news")
    with patch.object(news.settings, "NEWS_API_KEY", None):
        r = TestClient(app).post("/news/fetch", json={"symbols": ["AAPL"]})
    assert r.status_code == 503
    assert "NEWS_API_KEY" in r.json()["detail"]


def test_fetch_endpoint_saves_without_scoring_and_queues_the_worker():
    app = FastAPI()
    app.include_router(news.router, prefix="/news")
    app.dependency_overrides[news.get_db] = lambda: MagicMock()
    fetcher = MagicMock()
    fetcher.fetch_from_newsapi.return_value = [{"title": "a"}]
    fetcher.save_articles_with_sentiment.return_value = 1
    with patch.object(news.settings, "NEWS_API_KEY", "key"), \
         patch.object(news, "NewsFetcher", return_value=fetcher), \
         patch.object(news, "score_news_task") as task:
        r = TestClient(app).post("/news/fetch", json={"symbols": ["T.TO"]})
    assert r.status_code == 200 and r.json()["articles_saved"] == 1
    fetcher.save_articles_with_sentiment.assert_called_once_with([{"title": "a"}], analyze_sentiment=False)
    task.delay.assert_called_once_with(["T.TO"])


def test_hourly_fetch_saves_unscored_then_hands_scoring_to_its_own_task():
    fetcher = MagicMock()
    fetcher.fetch_from_newsapi.return_value = [{"title": "real"}]
    fetcher.save_articles_with_sentiment.return_value = 1
    with patch.object(news_tasks.settings, "NEWS_API_KEY", "key"), \
         patch.object(news_tasks, "SessionLocal"), \
         patch.object(news_tasks, "NewsFetcher", return_value=fetcher), \
         patch.object(news_tasks, "score_news_task") as score:
        result = news_tasks.fetch_news_task.run(symbols=["T.TO"], days=1)
    fetcher.save_articles_with_sentiment.assert_called_once_with([{"title": "real"}], analyze_sentiment=False)
    score.delay.assert_called_once_with(["T.TO"])
    assert result["articles_saved"] == 1


def test_single_symbol_fetch_also_saves_unscored_and_queues_scoring():
    fetcher = MagicMock()
    fetcher.fetch_from_newsapi.return_value = []
    fetcher.save_articles_with_sentiment.return_value = 0
    with patch.object(news_tasks.settings, "NEWS_API_KEY", "key"), \
         patch.object(news_tasks, "SessionLocal"), \
         patch.object(news_tasks, "NewsFetcher", return_value=fetcher), \
         patch.object(news_tasks, "score_news_task") as score:
        news_tasks.fetch_news_for_symbol_task.run("T.TO")
    fetcher.save_articles_with_sentiment.assert_called_once_with([], analyze_sentiment=False)
    score.delay.assert_called_once_with(["T.TO"])
