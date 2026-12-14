"""Spaces around a typed symbol must not make it a different symbol."""
from app.schemas.alert import AlertCreate
from app.schemas.portfolio import HoldingBase, TransactionBase


def test_symbols_are_trimmed():
    assert HoldingBase(symbol=" t.to ", shares=1, average_cost=1).symbol == "t.to"
    assert TransactionBase(symbol="T.TO ", transaction_type="buy", shares=1, price_per_share=1,
                           transaction_date="2026-01-01T00:00:00").symbol == "T.TO"
    assert AlertCreate(symbol=" T.TO", condition="PRICE_ABOVE", threshold_value=1).symbol == "T.TO"
