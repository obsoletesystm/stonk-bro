"""The test-notification endpoint: it says why it cannot send, and never sends without a webhook."""
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import alerts

client = TestClient(_app := FastAPI())
_app.include_router(alerts.router, prefix="/alerts")


def test_no_webhook_is_409_and_nothing_is_sent(monkeypatch):
    monkeypatch.delenv("DISCORD_WEBHOOK_URL", raising=False)
    with patch.object(alerts, "send_discord_webhook") as send:
        r = client.post("/alerts/test-notification")
    assert r.status_code == 409 and "DISCORD_WEBHOOK_URL" in r.json()["detail"]
    send.assert_not_called()


def test_sends_to_the_configured_webhook(monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://example.test/hook")
    with patch.object(alerts, "send_discord_webhook", return_value=True) as send:
        assert client.post("/alerts/test-notification").json() == {"status": "sent"}
    assert send.call_args.args[0] == "https://example.test/hook"


def test_discord_refusing_is_502(monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://example.test/hook")
    with patch.object(alerts, "send_discord_webhook", return_value=False):
        assert client.post("/alerts/test-notification").status_code == 502


def test_price_alert_task_leaves_news_alerts_to_the_news_task():
    from app.tasks import alert_tasks
    with patch.object(alert_tasks, "SessionLocal"), \
         patch.object(alert_tasks.AlertService, "check_all_active_alerts", return_value=[]) as check:
        assert alert_tasks.check_all_alerts_task.run()["status"] == "success"
    assert check.call_args.kwargs["include_news"] is False
