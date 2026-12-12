"""The room endpoint uses Toronto's date."""
from datetime import date
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import tfsa
from app.core.db import Base, get_db
from app.models.portfolio import CashMovement, Portfolio


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[Portfolio.__table__, CashMovement.__table__])
    Session = sessionmaker(bind=engine)

    def override():
        with Session() as s:
            yield s

    app = FastAPI()
    app.include_router(tfsa.router, prefix="/tfsa")
    app.dependency_overrides[get_db] = override
    return TestClient(app)


def test_the_year_comes_from_the_toronto_date(client):
    with patch.object(tfsa, "today_in_toronto", return_value=date(2027, 12, 31)):
        r = client.get("/tfsa/room?birth_year=1990&other_contributions=0").json()
    assert r["limits_through"] == 2027 and not r["limits_out_of_date"]
    with patch.object(tfsa, "today_in_toronto", return_value=date(2028, 1, 1)):
        r = client.get("/tfsa/room?birth_year=1990&other_contributions=0").json()
    assert r["limits_through"] == 2027 and r["limits_out_of_date"]  # 2028 is not in the table yet
