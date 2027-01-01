"""Alert-related Celery tasks"""
from celery.exceptions import SoftTimeLimitExceeded
import logging
import os
from celery import Task
from app.celery_app import celery_app
from app.core.db import SessionLocal
from app.services.alert_service import AlertService
from app.services.news_notices import raise_notices
from app.utils.discord import send_price_alert_discord, send_news_alert_discord

logger = logging.getLogger(__name__)


class DatabaseTask(Task):
    """Base task with database session"""
    _db = None

    @property
    def db(self):
        if self._db is None:
            self._db = SessionLocal()
        return self._db

    def after_return(self, *args, **kwargs):
        if self._db is not None:
            self._db.close()
            self._db = None


@celery_app.task(bind=True, base=DatabaseTask, name="check_alerts")
def check_all_alerts_task(self):
    """
    Check all active price alerts and trigger notifications. News alerts belong to
    check_news_alerts: if both tasks checked them, one alert could trigger twice.

    This task:
    1. Gets all active price alerts
    2. Checks each alert's condition
    3. Triggers alerts that meet their conditions
    4. Sends email notifications for triggered alerts
    """
    logger.info("Starting price alert check...")

    try:
        triggered = AlertService.check_all_active_alerts(self.db, include_news=False)  # check_news_alerts owns news alerts

        logger.info(f"Checked alerts. Triggered: {len(triggered)}")

        # Send notifications for each triggered alert
        for alert_info in triggered:
            send_alert_notification_task.delay(
                alert_id=alert_info["alert_id"],
                symbol=alert_info["symbol"],
                condition=alert_info["condition"],
                threshold=alert_info["threshold"],
                current_price=alert_info.get("current_price"),
                current_sentiment=alert_info.get("current_sentiment"),
                article_count=alert_info.get("article_count"),
                message=alert_info["message"],
                history_id=alert_info["history_id"],
                alert_type=alert_info.get("type", "price")
            )

        return {
            "status": "success",
            "triggered_count": len(triggered),
            "alerts": triggered
        }

    except SoftTimeLimitExceeded:  # the time limit must stop the task, not be reported as an ordinary error
        raise
    except Exception as e:
        logger.exception(f"Error checking alerts: {e}")
        return {
            "status": "error",
            "error": str(e)
        }


@celery_app.task(bind=True, base=DatabaseTask, name="check_news_alerts")
def check_news_alerts_task(self):
    """
    Check only news-based alerts

    This task runs more frequently than price alerts
    to catch sentiment changes quickly.
    """
    logger.info("Starting news alert check...")

    try:
        from app.services.news_alert_service import NewsAlertService

        triggered = NewsAlertService.check_all_news_alerts(self.db)

        logger.info(f"Checked news alerts. Triggered: {len(triggered)}")

        # Send notifications for each triggered alert
        for alert_info in triggered:
            send_alert_notification_task.delay(
                alert_id=alert_info["alert_id"],
                symbol=alert_info["symbol"],
                condition=alert_info["condition"],
                threshold=alert_info["threshold"],
                current_price=None,
                current_sentiment=alert_info.get("current_sentiment"),
                article_count=alert_info.get("article_count"),
                message=alert_info["message"],
                history_id=alert_info["history_id"],
                alert_type="news"
            )

        # Stocks you do not hold that started trending. A failure here must not lose the alerts above.
        try:
            logger.info(f"News notices raised: {raise_notices(self.db)}")
        except SoftTimeLimitExceeded:
            raise
        except Exception as e:
            self.db.rollback()
            logger.exception(f"Error raising news notices: {e}")

        return {
            "status": "success",
            "triggered_count": len(triggered),
            "alerts": triggered
        }

    except SoftTimeLimitExceeded:  # the time limit must stop the task, not be reported as an ordinary error
        raise
    except Exception as e:
        logger.exception(f"Error checking news alerts: {e}")
        return {
            "status": "error",
            "error": str(e)
        }


@celery_app.task(
    bind=True,
    base=DatabaseTask,
    name="send_alert_notification",
    autoretry_for=(Exception,),
    max_retries=5,
    retry_backoff=True,
    retry_backoff_max=600,
)
def send_alert_notification_task(
    self,
    alert_id: int,
    symbol: str,
    condition: str,
    threshold: float,
    current_price: float = None,
    current_sentiment: float = None,
    article_count: int = None,
    message: str = None,
    history_id: int = None,
    alert_type: str = "price"
):
    """
    Send email notification for triggered alert

    Args:
        alert_id: Alert ID
        symbol: Stock symbol
        condition: Alert condition
        threshold: Threshold value
        current_price: Current price (for price alerts)
        current_sentiment: Current sentiment (for news alerts)
        article_count: Article count (for news alerts)
        message: Custom alert message
        history_id: Alert history record ID
        alert_type: 'price' or 'news'
    """
    logger.info(f"Sending {alert_type} notification for alert {alert_id} ({symbol})...")

    # Nothing can succeed without a webhook, so skip instead of retrying
    if not os.getenv("DISCORD_WEBHOOK_URL"):
        logger.warning("DISCORD_WEBHOOK_URL not set; notification skipped")
        return {"status": "skipped", "alert_id": alert_id, "reason": "no_webhook"}

    try:
        # Send Discord notification based on alert type
        if alert_type == "news":
            success = send_news_alert_discord(
                alert_id=alert_id,
                symbol=symbol,
                condition=condition,
                threshold=threshold,
                current_sentiment=current_sentiment,
                article_count=article_count,
                message=message
            )
        else:  # price alert
            success = send_price_alert_discord(
                alert_id=alert_id,
                symbol=symbol,
                condition=condition,
                threshold=threshold,
                current_price=current_price,
                message=message
            )

        # Raise so Celery retries; the alert is already TRIGGERED and is never checked again
        if not success:
            raise RuntimeError(f"{alert_type} notification failed for alert {alert_id}")

        if history_id:
            AlertService.mark_notification_sent(self.db, history_id)

        return {
            "status": "success",
            "alert_id": alert_id,
            "symbol": symbol,
            "alert_type": alert_type
        }
    except Exception as e:
        logger.exception(f"Error sending notification for alert {alert_id}: {e}")
        raise
