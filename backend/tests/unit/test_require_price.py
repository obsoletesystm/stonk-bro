"""A symbol with no price is refused, so a typo or a missing .TO is not saved."""
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi import HTTPException

from app.services.data_fetcher import require_price

PRICED = pd.DataFrame([{"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0, "Volume": 1}])


def test_a_symbol_with_a_price_passes():
    with patch("app.services.data_fetcher.yf.Ticker") as ticker:
        ticker.return_value.history.return_value = PRICED
        require_price("shop.to")
    ticker.assert_called_once_with("SHOP.TO")


@pytest.mark.parametrize("history", [{"return_value": pd.DataFrame()}, {"side_effect": RuntimeError("down")}])
def test_no_price_or_yahoo_failing_is_refused_with_the_hint(history):
    with patch("app.services.data_fetcher.yf.Ticker") as ticker:
        ticker.return_value.history.configure_mock(**history)
        with pytest.raises(HTTPException) as refused:
            require_price("nope")
    assert refused.value.status_code == 422
    assert ".TO" in refused.value.detail
