"""The weekly job queues one training per held stock."""
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.models.portfolio import Portfolio, PortfolioHolding
from app.tasks import ml_tasks


def test_each_held_stock_is_queued_once():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[Portfolio.__table__, PortfolioHolding.__table__])
    Session = sessionmaker(bind=engine)
    with Session() as db:
        db.add_all([Portfolio(id=1, name="a"), Portfolio(id=2, name="b")])
        db.add_all([PortfolioHolding(portfolio_id=p, symbol=s, shares=1, average_cost=1)
                    for p, s in ((1, "T.TO"), (2, "T.TO"), (1, "AAPL"))])
        db.commit()
    with patch.object(ml_tasks, "SessionLocal", Session), patch.object(ml_tasks.train_model_task, "delay") as delay:
        assert ml_tasks.train_holdings_task.run() == {"queued": ["AAPL", "T.TO"]}
    assert [c.args for c in delay.call_args_list] == [("AAPL", "xgboost", "returns", 1, 1500),
                                                      ("T.TO", "xgboost", "returns", 1, 1500)]
