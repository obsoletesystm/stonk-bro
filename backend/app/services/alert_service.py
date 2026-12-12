"""Alert service"""
import logging
from sqlalchemy.orm import Session
from sqlalchemy import and_
from typing import List, Optional
from datetime import datetime
import yfinance as yf
import json

from app.models.alert import Alert, AlertHistory, AlertCondition, AlertStatus
from app.schemas.alert import AlertCreate, AlertUpdate, check_threshold
from app.services.data_fetcher import complete_rows
from app.services.news_alert_service import NewsAlertService

logger = logging.getLogger(__name__)


class AlertService:
    """Service for managing alerts"""

    @staticmethod
    def create_alert(db: Session, alert: AlertCreate) -> Alert:
        """Create a new alert"""
        db_alert = Alert(
            symbol=alert.symbol.upper(),
            condition=alert.condition,
            threshold_value=alert.threshold_value,
            message=alert.message,
            status=AlertStatus.ACTIVE
        )
        db.add(db_alert)
        db.commit()
        db.refresh(db_alert)
        return db_alert

    @staticmethod
    def get_alert(db: Session, alert_id: int) -> Optional[Alert]:
        """Get alert by ID"""
        return db.query(Alert).filter(Alert.id == alert_id).first()

    @staticmethod
    def get_alerts(
        db: Session,
        symbol: Optional[str] = None,
        status: Optional[AlertStatus] = None,
        skip: int = 0,
        limit: int = 100
    ) -> List[Alert]:
        """Get alerts with optional filtering"""
        query = db.query(Alert)

        if symbol:
            query = query.filter(Alert.symbol == symbol.upper())

        if status:
            query = query.filter(Alert.status == status)

        return query.offset(skip).limit(limit).all()

    @staticmethod
    def get_active_alerts(db: Session) -> List[Alert]:
        """Get all active alerts"""
        return db.query(Alert).filter(Alert.status == AlertStatus.ACTIVE).all()

    @staticmethod
    def update_alert(db: Session, alert_id: int, alert_update: AlertUpdate) -> Optional[Alert]:
        """Update an alert. Raises ValueError if the threshold does not fit the condition."""
        db_alert = AlertService.get_alert(db, alert_id)
        if not db_alert:
            return None

        update_data = alert_update.model_dump(exclude_unset=True)
        # The new threshold must fit the condition the alert will have after this update
        condition = update_data.get('condition', db_alert.condition)
        threshold = update_data.get('threshold_value', db_alert.threshold_value)
        if condition is None or threshold is None:
            raise ValueError("condition and threshold_value cannot be empty")
        check_threshold(condition, threshold)

        for field, value in update_data.items():
            setattr(db_alert, field, value)

        db.commit()
        db.refresh(db_alert)
        return db_alert

    @staticmethod
    def delete_alert(db: Session, alert_id: int) -> bool:
        """Delete an alert"""
        db_alert = AlertService.get_alert(db, alert_id)
        if not db_alert:
            return False

        db.delete(db_alert)
        db.commit()
        return True

    @staticmethod
    def check_alert_condition(
        alert: Alert,
        current_price: float,
        prev_close: Optional[float] = None,
        volume: Optional[float] = None
    ) -> bool:
        """
        Check if a price alert condition is met

        Args:
            alert: The alert to check
            current_price: Latest close
            prev_close: Close before the latest one (needed for PRICE_CHANGE_PERCENT)
            volume: Latest volume (needed for VOLUME_ABOVE)

        Returns:
            True if alert should trigger. False when the data a condition needs is missing.
        """
        if alert.condition == AlertCondition.PRICE_ABOVE:
            return current_price > alert.threshold_value

        if alert.condition == AlertCondition.PRICE_BELOW:
            return current_price < alert.threshold_value

        if alert.condition == AlertCondition.PRICE_CHANGE_PERCENT:
            # threshold_value is a percentage (5 means 5%), up or down
            if not prev_close:
                return False
            return abs((current_price - prev_close) / prev_close * 100) >= alert.threshold_value

        if alert.condition == AlertCondition.VOLUME_ABOVE:
            return volume is not None and volume > alert.threshold_value

        return False

    @staticmethod
    def trigger_alert(
        db: Session,
        alert: Alert,
        current_price: Optional[float] = None,
        sentiment: Optional[float] = None,
        article_count: Optional[int] = None,
        details: Optional[dict] = None
    ) -> AlertHistory:
        """
        Trigger an alert and create history record

        Args:
            db: Database session
            alert: Alert to trigger
            current_price: Price that triggered the alert (for price alerts)
            sentiment: Sentiment that triggered the alert (for news alerts)
            article_count: Article count (for news alerts)
            details: Additional trigger details

        Returns:
            AlertHistory record
        """
        # Update alert status
        alert.status = AlertStatus.TRIGGERED
        alert.triggered_at = datetime.now()

        # Create history record
        history = AlertHistory(
            alert_id=alert.id,
            price_at_trigger=current_price,
            sentiment_at_trigger=sentiment,
            articles_count=article_count,
            trigger_details=json.dumps(details) if details else None,
            notification_sent=False
        )

        db.add(history)
        db.commit()
        db.refresh(history)

        return history

    @staticmethod
    def mark_notification_sent(db: Session, history_id: int):
        """Mark notification as sent in history"""
        history = db.query(AlertHistory).filter(AlertHistory.id == history_id).first()
        if history:
            history.notification_sent = True
            db.commit()

    @staticmethod
    def get_alert_history(db: Session, alert_id: int) -> List[AlertHistory]:
        """Get history for a specific alert"""
        return db.query(AlertHistory).filter(
            AlertHistory.alert_id == alert_id
        ).order_by(AlertHistory.triggered_at.desc()).all()

    @staticmethod
    def check_all_active_alerts(db: Session, include_news: bool = True) -> List[dict]:
        """
        Check all active alerts and trigger any that meet conditions

        Args:
            db: Database session
            include_news: Whether to check news-based alerts

        Returns:
            List of triggered alerts with details
        """
        triggered = []

        # Check price-based alerts
        price_conditions = [
            AlertCondition.PRICE_ABOVE,
            AlertCondition.PRICE_BELOW,
            AlertCondition.PRICE_CHANGE_PERCENT,
            AlertCondition.VOLUME_ABOVE
        ]

        price_alerts = db.query(Alert).filter(
            Alert.status == AlertStatus.ACTIVE,
            Alert.condition.in_(price_conditions)
        ).all()

        # One yfinance call per symbol, however many alerts watch it
        by_symbol = {}
        for alert in price_alerts:
            by_symbol.setdefault(alert.symbol, []).append(alert)

        for symbol, alerts in by_symbol.items():
            try:
                hist = complete_rows(yf.Ticker(symbol).history(period="2d"))
                if hist.empty:
                    continue
                current_price = float(hist['Close'].iloc[-1])
                prev_close = float(hist['Close'].iloc[-2]) if len(hist) > 1 else None
                volume = float(hist['Volume'].iloc[-1])
            except Exception as e:
                logger.warning(f"Error fetching {symbol} for alerts: {e}")
                continue

            for alert in alerts:
                try:
                    if AlertService.check_alert_condition(alert, current_price, prev_close, volume):
                        history = AlertService.trigger_alert(db, alert, current_price=current_price)

                        triggered.append({
                            "alert_id": alert.id,
                            "symbol": alert.symbol,
                            "condition": alert.condition.value,
                            "threshold": alert.threshold_value,
                            "current_price": current_price,
                            "message": alert.message,
                            "history_id": history.id,
                            "type": "price"
                        })
                except Exception as e:
                    logger.exception(f"Error checking price alert {alert.id}: {e}")

        # Check news-based alerts
        if include_news:
            try:
                news_triggered = NewsAlertService.check_all_news_alerts(db)
                for alert_data in news_triggered:
                    alert_data['type'] = 'news'
                    triggered.append(alert_data)
            except Exception as e:
                logger.exception(f"Error checking news alerts: {e}")

        return triggered
