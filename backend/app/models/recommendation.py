"""Suggested alerts the user turned down"""
from sqlalchemy import Column, DateTime, String
from sqlalchemy.sql import func

from app.core.db import Base


class DismissedRecommendation(Base):
    __tablename__ = "dismissed_recommendations"

    symbol = Column(String(10), primary_key=True)
    condition = Column(String(30), primary_key=True)  # an AlertCondition value
    dismissed_at = Column(DateTime(timezone=True), server_default=func.now())
