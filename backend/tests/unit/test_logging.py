"""Pod logs need levels, so app code logs through logging, and a task time limit is never swallowed."""
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from celery.exceptions import SoftTimeLimitExceeded

from app.tasks import alert_tasks, news_tasks


def test_app_code_does_not_print():
    app = Path(__file__).resolve().parents[2] / "app"
    offenders = [f"{p.relative_to(app)}:{n}" for p in app.rglob("*.py")
                 for n, line in enumerate(p.read_text().splitlines(), 1) if re.match(r"\s*print\(", line)]
    assert offenders == []


def test_fetch_news_task_lets_the_time_limit_through():
    fetcher = MagicMock()
    fetcher.fetch_from_newsapi.side_effect = SoftTimeLimitExceeded()
    with patch.object(news_tasks.settings, "NEWS_API_KEY", "key"), \
         patch.object(news_tasks, "SessionLocal"), \
         patch.object(news_tasks, "NewsFetcher", return_value=fetcher):
        with pytest.raises(SoftTimeLimitExceeded):
            news_tasks.fetch_news_task.run(symbols=["AAPL"])


def test_alert_task_lets_the_time_limit_through_but_reports_other_errors():
    with patch.object(alert_tasks.AlertService, "check_all_active_alerts", side_effect=SoftTimeLimitExceeded()):
        with pytest.raises(SoftTimeLimitExceeded):
            alert_tasks.check_all_alerts_task.run()
    with patch.object(alert_tasks.AlertService, "check_all_active_alerts", side_effect=RuntimeError("boom")):
        assert alert_tasks.check_all_alerts_task.run()["status"] == "error"
