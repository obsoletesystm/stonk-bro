"""Alert schemas"""
from typing import Annotated
from pydantic import StringConstraints, BaseModel, Field, model_validator
from datetime import datetime
from typing import Optional
from app.models.alert import AlertCondition, AlertStatus


SENTIMENT_LEVELS = (AlertCondition.SENTIMENT_ABOVE, AlertCondition.SENTIMENT_BELOW)


def check_threshold(condition: AlertCondition, value: float) -> None:
    """Raise ValueError if the threshold makes no sense for the condition.

    A sentiment level sits on the -1 to 1 scale and is often negative ("below -0.5"). Every other
    condition is a price, a percentage, a volume, a change or a multiplier: zero or less would
    fire at the next check whatever the market does.
    """
    if condition in SENTIMENT_LEVELS:
        if not -1 <= value <= 1:
            raise ValueError("A sentiment threshold must be between -1 and 1")
    elif value <= 0:
        raise ValueError("The threshold must be more than 0")


# Trimmed: "T.TO " would be saved as a different symbol
Symbol = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]


class RecommendationKey(BaseModel):
    """Which suggestion: one per stock and condition"""
    symbol: Symbol
    condition: AlertCondition


class AlertBase(BaseModel):
    """Base alert schema"""
    symbol: Symbol = Field(..., description="Stock symbol")
    condition: AlertCondition = Field(..., description="Alert condition type")
    threshold_value: float = Field(..., description="Threshold value for alert")
    message: Optional[str] = Field(None, max_length=500, description="Custom alert message")


class AlertCreate(AlertBase):
    """Schema for creating an alert"""

    @model_validator(mode="after")
    def threshold_fits_condition(self):
        check_threshold(self.condition, self.threshold_value)
        return self


class AlertUpdate(BaseModel):
    """Schema for updating an alert"""
    condition: Optional[AlertCondition] = None
    threshold_value: Optional[float] = None  # checked against the condition in AlertService.update_alert
    status: Optional[AlertStatus] = None
    message: Optional[str] = Field(None, max_length=500)


class AlertResponse(AlertBase):
    """Schema for alert response"""
    id: int
    status: AlertStatus
    created_at: datetime
    triggered_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AlertHistoryResponse(BaseModel):
    """Schema for alert history response"""
    id: int
    alert_id: int
    triggered_at: datetime
    price_at_trigger: Optional[float] = None
    notification_sent: bool
    # News alert fields
    sentiment_at_trigger: Optional[float] = None
    articles_count: Optional[int] = None
    trigger_details: Optional[str] = None

    class Config:
        from_attributes = True


class AlertWithHistory(AlertResponse):
    """Alert with full trigger history"""
    history: list[AlertHistoryResponse] = []

    class Config:
        from_attributes = True
