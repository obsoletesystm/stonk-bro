"""Predictions as they were made, to check them against what happened"""
from sqlalchemy import Boolean, Column, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.sql import func

from app.core.db import Base


class PredictionLog(Base):
    """The next-day return a model predicted from one session's close, and the return that followed."""
    __tablename__ = "prediction_log"
    __table_args__ = (UniqueConstraint("symbol", "session_date", name="uq_prediction_log_symbol_session"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False, index=True)
    session_date = Column(Date, nullable=False, index=True)  # the day of the close it was predicted from
    predicted = Column(Float, nullable=False)  # as a fraction: 0.01 is +1%
    beats_baseline = Column(Boolean, nullable=True)  # whether the app showed it, at the time
    actual = Column(Float, nullable=True)  # empty until the next close is known
    created_at = Column(DateTime(timezone=True), server_default=func.now())
