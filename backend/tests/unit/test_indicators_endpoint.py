"""The indicators endpoints ask for a year of history unless told otherwise."""
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import indicators
from app.core.db import get_db

app = FastAPI()
app.include_router(indicators.router, prefix="/indicators")
app.dependency_overrides[get_db] = lambda: None
client = TestClient(app)


def test_the_default_is_a_year_of_calendar_days_so_the_200_day_average_exists():
    with patch.object(indicators.IndicatorService, "calculate_all_indicators", return_value={"error": "none"}) as calc:
        client.get("/indicators/T.TO")
        client.get("/indicators/T.TO?days=100")
    assert [c.args[2] for c in calc.call_args_list] == [365, 100]


def test_the_single_indicator_endpoints_default_to_a_year_too():
    import pandas as pd
    with patch.object(indicators.IndicatorService, "get_historical_data", return_value=pd.DataFrame()) as get:
        for path in ("sma", "rsi", "macd", "bollinger"):
            client.get(f"/indicators/T.TO/{path}")
    assert [c.args[2] for c in get.call_args_list] == [365, 365, 365, 365]
