"""Reddit collection task: missing credentials skip quietly, a failed login raises."""
from unittest.mock import MagicMock, patch

import pytest

from app.tasks import sentiment_tasks


def test_no_credentials_skips_without_touching_reddit():
    with patch.object(sentiment_tasks.settings, "REDDIT_CLIENT_ID", None):
        result = sentiment_tasks.collect_reddit_content_task.run()
    assert result == {"status": "skipped", "reason": "no_credentials"}


def test_failed_login_with_credentials_raises_so_celery_retries():
    scraper = MagicMock()
    scraper.is_authenticated.return_value = False
    with patch.object(sentiment_tasks.settings, "REDDIT_CLIENT_ID", "id"), \
         patch.object(sentiment_tasks.settings, "REDDIT_CLIENT_SECRET", "secret"), \
         patch("app.services.reddit_scraper.get_reddit_scraper", return_value=scraper):
        with pytest.raises(RuntimeError):
            sentiment_tasks.collect_reddit_content_task.run()
