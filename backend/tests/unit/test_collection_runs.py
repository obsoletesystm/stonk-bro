"""Each news collection is recorded, and the API lists the runs and queues a new one."""
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import collection
from app.models.sentiment import CollectionRun, ScrapedSource
from app.tasks import sentiment_tasks

task = sentiment_tasks.collect_news_content_task


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    CollectionRun.__table__.create(engine)
    ScrapedSource.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def collect(db, **aggregator):
    fake = MagicMock()
    fake.parse_multiple_feeds.configure_mock(**aggregator)
    with patch.object(task, "_db", db), \
         patch("app.services.news_aggregator.get_news_aggregator", return_value=fake):
        return task.run()


def test_a_run_records_what_each_feed_gave(db):
    collect(db, return_value={"A": {"articles_scraped": 3}, "B": {"articles_scraped": 0, "error": "404"}})
    (run,) = collection.list_runs(limit=20, db=db)
    assert (run.status, run.new_items, run.error) == ("success", 3, None)
    assert run.feeds == [{"name": "A", "new": 3, "error": None}, {"name": "B", "new": 0, "error": "404"}]


def test_a_failed_run_is_recorded_and_still_raises(db):
    with pytest.raises(RuntimeError):
        collect(db, side_effect=RuntimeError("boom"))
    (run,) = collection.list_runs(limit=20, db=db)
    assert (run.status, run.new_items, run.error) == ("failed", 0, "boom")


def test_runs_are_listed_newest_first(db):
    collect(db, return_value={"A": {"articles_scraped": 1}})
    collect(db, return_value={})
    assert [r.status for r in collection.list_runs(limit=20, db=db)] == ["skipped", "success"]


def test_run_now_queues_the_collection():
    with patch.object(task, "delay", return_value=MagicMock(id="abc")) as delay:
        assert collection.start_run() == {"task_id": "abc"}
    delay.assert_called_once_with()


def test_news_feeds_are_listed_and_switched_and_the_key_is_never_returned(db):
    db.add_all([ScrapedSource(id=1, source_type="news", identifier="https://x/rss", name="X", is_active=True),
                ScrapedSource(id=2, source_type="reddit", identifier="stocks", name="r/stocks", is_active=True)])
    db.commit()
    with patch.object(collection.settings, "NEWS_API_KEY", "secret-key"):
        listed = collection.Sources.model_validate(collection.list_sources(db=db), from_attributes=True)
    assert [f.name for f in listed.feeds] == ["X"] and listed.newsapi_key_set
    assert "secret-key" not in listed.model_dump_json()

    assert collection.switch_source(1, collection.SourceSwitch(is_active=False), db=db).is_active is False
    assert db.get(ScrapedSource, 1).is_active is False
    for missing in (2, 99):  # a Reddit source is not a news feed
        with pytest.raises(HTTPException) as e:
            collection.switch_source(missing, collection.SourceSwitch(is_active=False), db=db)
        assert e.value.status_code == 404
    assert db.get(ScrapedSource, 2).is_active is True
