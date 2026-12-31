"""Penny stock watch list scorecard"""
from sqlalchemy import JSON, Column, Date, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.sql import func

from app.core.db import Base


class WatchPick(Base):
    """One stock on the watch list for one trading session, and how it moved afterwards.

    `outcomes` maps a number of trading days ("1", "5", "20") to the price change since the list date,
    or to "no_quote" when the stock had no price by the deadline. A horizon not in the dict is not measured yet.
    """
    __tablename__ = "watch_picks"
    __table_args__ = (UniqueConstraint("symbol", "session_date", name="uq_watch_picks_symbol_session"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False, index=True)
    session_date = Column(Date, nullable=False, index=True)  # the trading day of the prices the scan read
    rank = Column(Integer, nullable=False)  # 1 is the highest relative volume
    price = Column(Float, nullable=False)  # for display only: changes come from one history fetch, not from this
    currency = Column(String(3), nullable=True)
    exchange = Column(String(50), nullable=True)
    name = Column(String(255), nullable=True)
    rel_volume = Column(Float, nullable=True)
    articles = Column(Integer, nullable=True)  # distinct headlines of the last 48 hours when listed; empty if not known
    catalysts = Column(JSON, nullable=True)  # their tags
    outcomes = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
