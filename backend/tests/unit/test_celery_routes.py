"""Slow Ollama tasks run on their own queue so they cannot fill the worker that checks alerts."""
import pytest

from app.celery_app import SLOW_TASKS, celery_app
import app.tasks.alert_tasks  # noqa: F401  register the tasks
import app.tasks.data_tasks  # noqa: F401
import app.tasks.news_tasks  # noqa: F401
import app.tasks.sentiment_tasks  # noqa: F401


def queue_of(task_name):
    return celery_app.amqp.router.route({}, task_name)["queue"].name


@pytest.mark.parametrize("name", SLOW_TASKS)
def test_slow_tasks_go_to_the_slow_queue(name):
    assert name in celery_app.tasks  # a renamed task would silently fall back to the default queue
    assert queue_of(name) == "slow"


@pytest.mark.parametrize("name", ["check_alerts", "check_news_alerts", "send_alert_notification",
                                  "app.tasks.data_tasks.fetch_daily_data_task",
                                  "app.tasks.news_tasks.fetch_news_task"])
def test_alert_and_price_tasks_stay_on_the_default_queue(name):
    assert name in celery_app.tasks
    assert queue_of(name) == "celery"
