"""/ready answers 200 only while the database does, since the api pod's readiness probe uses it."""
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.db import get_db
from app.api.v1.endpoints.health import readiness_check

app = FastAPI()
app.add_api_route("/ready", readiness_check, methods=["GET"])  # as main.py does


def ready(db):
    app.dependency_overrides[get_db] = lambda: db
    try:
        return TestClient(app).get("/ready")
    finally:
        app.dependency_overrides.clear()


def test_ready_when_the_database_answers():
    r = ready(MagicMock())
    assert (r.status_code, r.json()) == (200, {"status": "ready"})


def test_not_ready_when_the_database_is_down():
    db = MagicMock()
    db.execute.side_effect = OSError("connection refused")
    r = ready(db)
    assert r.status_code == 503 and "database" in r.json()["detail"]
