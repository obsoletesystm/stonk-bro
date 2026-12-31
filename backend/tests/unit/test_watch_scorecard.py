"""Penny stock watch list scorecard: saving the lists, measuring the picks, and the totals."""
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import watch as watch_endpoint
from app.core.db import Base, get_db
from app.models.watch import WatchPick
from app.services import watch_scorecard as sc

DAY = date(2026, 12, 1)  # a Tuesday


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, [WatchPick.__table__])
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def row(symbol, session="2026-12-01", price=1.0):
    return {"symbol": symbol, "price": price, "currency": "CAD", "exchange": "TSXV", "name": symbol + " Corp",
            "rel_volume": 3.0, "session": session}


def series(start, closes):
    """Daily closes on consecutive weekdays from start."""
    out, d = [], start
    for c in closes:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        out.append({"timestamp": f"{d.isoformat()}T00:00:00-05:00", "close": c})
        d += timedelta(days=1)
    return out


class Fetcher:
    """DataFetcher stand-in: a history per symbol, [] for any other, and a record of the calls."""
    def __init__(self, histories):
        self.histories, self.calls = histories, []

    def fetch_historical_yfinance(self, symbol, period, use_cache):
        assert period == "3mo" and use_cache is False
        self.calls.append(symbol)
        return self.histories.get(symbol, [])


def add_pick(db, symbol="AAA", session=DAY, outcomes=None):
    db.add(WatchPick(symbol=symbol, session_date=session, rank=1, price=1.0, outcomes=outcomes or {}))
    db.commit()


def test_a_list_is_saved_once_per_symbol_per_session_and_ranked_in_order(db):
    assert sc.record_picks(db, [row("A"), row("B"), row("C", session=None)], date(2026, 12, 3)) == 3
    assert sc.record_picks(db, [row("A"), row("B")], date(2026, 12, 2)) == 0  # a market holiday repeats the list
    assert sc.record_picks(db, [row("A", session="2026-12-02")], date(2026, 12, 2)) == 1  # the next session counts
    picks = {(p.symbol, p.session_date): p for p in db.query(WatchPick)}
    assert picks[("B", DAY)].rank == 2 and picks[("A", DAY)].outcomes == {}
    assert ("C", date(2026, 12, 3)) in picks  # no prices: filed under the scan's day


def test_the_change_comes_from_one_series_so_a_reverse_split_is_not_a_gain(db):
    # a 10-for-1 reverse split after the list date: the stored price was $0.05, and Yahoo now gives $0.50 closes
    add_pick(db, "SPLIT")
    adjusted = series(DAY, [0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5])
    sc.settle(db, DAY + timedelta(days=7), Fetcher({"SPLIT": adjusted}))
    p = db.query(WatchPick).one()
    assert p.price == 1.0 and p.outcomes == {"1": 0.0, "5": 0.0}  # not +900%; 20 days is not due


def test_only_horizons_that_are_due_are_measured_and_each_symbol_is_fetched_once(db):
    add_pick(db, "AAA")
    add_pick(db, "AAA", session=DAY + timedelta(days=1))
    add_pick(db, "BBB")
    fetcher = Fetcher({"AAA": series(DAY, [1, 2, 3, 4, 5, 6, 7, 8]), "BBB": series(DAY, [1, 1, 1, 1, 1, 1, 1, 1])})
    # the day after the first list: only its 1-day horizon is due. The second list (a day later) is not.
    stats = sc.settle(db, DAY + timedelta(days=1), fetcher)
    assert stats == {"symbols": 2, "measured": 2, "no_quote": 0} and sorted(fetcher.calls) == ["AAA", "BBB"]
    first = db.query(WatchPick).filter_by(symbol="AAA", session_date=DAY).one()
    assert first.outcomes == {"1": 1.0}  # 1 -> 2
    fetcher.calls.clear()
    sc.settle(db, DAY + timedelta(days=1), fetcher)  # nothing new is due
    assert fetcher.calls == []
    sc.settle(db, DAY + timedelta(days=7), fetcher)  # the 5-day horizon is due now
    assert db.query(WatchPick).filter_by(symbol="AAA", session_date=DAY).one().outcomes == {"1": 1.0, "5": 5.0}  # 1 -> 6


def test_a_stock_with_no_price_is_no_quote_only_after_the_deadline(db):
    add_pick(db, "GONE")
    fetcher = Fetcher({})  # delisted: Yahoo gives nothing
    assert sc.settle(db, sc.deadline(DAY, 1), fetcher)["no_quote"] == 0  # still inside the spare days: try again
    assert db.query(WatchPick).one().outcomes == {}
    stats = sc.settle(db, sc.deadline(DAY, 1) + timedelta(days=1), fetcher)
    # 1 day is past its deadline; 5 days is checkable but still inside its own spare days
    assert stats["no_quote"] == 1 and db.query(WatchPick).one().outcomes == {"1": "no_quote"}


def test_the_totals_count_no_quote_as_down_100_percent_and_never_drop_it(db):
    add_pick(db, "UP", outcomes={"1": 0.5})
    add_pick(db, "FLAT", outcomes={"1": 0.0})
    add_pick(db, "DOWN", outcomes={"1": -0.2})
    add_pick(db, "GONE", outcomes={"1": "no_quote"})
    add_pick(db, "NEW")  # not measured yet
    one = sc.scorecard(db)["horizons"][0]
    assert (one["days"], one["settled"], one["up"], one["no_quote"]) == (1, 4, 1, 1)
    assert one["share_up"] == 0.25 and one["average"] == pytest.approx((0.5 + 0 - 0.2 - 1.0) / 4)
    assert [(w["symbol"], w["change"]) for w in one["worst"]] == [("GONE", None), ("DOWN", -0.2), ("FLAT", 0.0)]
    assert sc.scorecard(db)["picks"] == 5 and sc.scorecard(db)["horizons"][1]["share_up"] is None  # nothing at 5 days


def test_an_empty_scorecard_and_the_endpoint(db):
    empty = sc.scorecard(db)
    assert empty["picks"] == 0 and empty["first_session"] is None and empty["horizons"][0]["average"] is None
    add_pick(db, "UP", outcomes={"1": 0.5, "5": "no_quote"})
    app = FastAPI()
    app.include_router(watch_endpoint.router, prefix="/watch")
    app.dependency_overrides[get_db] = lambda: db
    body = TestClient(app).get("/watch/scorecard").json()
    assert body["picks"] == 1 and body["first_session"] == "2026-12-01"
    assert body["horizons"][0]["share_up"] == 1.0 and body["horizons"][1]["worst"][0]["change"] is None


class TaskDb:
    """Stands in for the task's database session; counts the rollbacks."""
    rollbacks = 0

    def rollback(self):
        TaskDb.rollbacks += 1


@pytest.mark.parametrize("recording_fails", [False, True])
def test_the_scan_task_saves_then_measures_and_a_scorecard_error_keeps_the_scan(monkeypatch, recording_fails):
    from app.services import watch, watch_news
    from app.tasks import sentiment_tasks

    calls = []
    TaskDb.rollbacks = 0

    def record(db, rows, scan_day):
        calls.append(("record", rows, scan_day))
        if recording_fails:
            raise RuntimeError("database down")
        return 2

    monkeypatch.setattr(watch, "run_scan", lambda db: {"status": "success", "screened": 5, "kept": 2})
    monkeypatch.setattr(watch, "load", lambda: {"rows": ["r1", "r2"]})
    monkeypatch.setattr(sc, "record_picks", record)
    monkeypatch.setattr(sc, "settle", lambda db, today: calls.append(("settle", today)) or {"measured": 0})
    monkeypatch.setattr(watch_news, "fetch", lambda db, rows: {"feeds": 2, "new": 1})
    monkeypatch.setattr(watch_news, "link", lambda db, rows: calls.append(("link",)) or 3)
    monkeypatch.setattr(watch_news, "articles", lambda db: {"A": []})
    monkeypatch.setattr(sc, "record_news", lambda db, rows, articles, day: calls.append(("news", articles)) or 2)
    monkeypatch.setattr(sentiment_tasks.watch_scan_task.__class__, "db", TaskDb(), raising=False)

    result = sentiment_tasks.watch_scan_task.run()

    assert result["status"] == "success" and result["kept"] == 2  # the scan result survives either way
    assert result["linked"] == 3 and result["news_saved"] == 2  # the news pass runs on its own, after the scorecard step
    assert [c[0] for c in calls][-2:] == ["link", "news"]  # the picks keep the news the link step found
    assert calls[0][:2] == ("record", ["r1", "r2"])  # saved first, from the scan just stored
    if recording_fails:
        assert [c[0] for c in calls if c[0] in ("record", "settle")] == ["record"]
        assert TaskDb.rollbacks == 1 and "scorecard" not in result
    else:
        assert [c[0] for c in calls if c[0] in ("record", "settle")] == ["record", "settle"]
        assert result["recorded"] == 2 and "scorecard" in result


def add_news_pick(db, symbol, articles, rel_volume=3.0, outcomes=None, session=DAY):
    db.add(WatchPick(symbol=symbol, session_date=session, rank=1, price=1.0, rel_volume=rel_volume,
                     articles=articles, catalysts=[], outcomes=outcomes or {}))
    db.commit()


def test_the_news_is_saved_on_the_pick_once_and_a_rerun_does_not_rewrite_it(db):
    sc.record_picks(db, [row("A"), row("B"), row("C", session="2026-11-30")], date(2026, 12, 1))
    articles = {"A": [{"title": "A closes private placement"}, {"title": "A drills 12 g/t"}], "B": []}
    assert sc.record_news(db, [row("A"), row("B"), row("C", session="2026-11-30"), row("GONE")], articles, date(2026, 12, 1)) == 3
    got = {p.symbol: (p.articles, p.catalysts) for p in db.query(WatchPick)}
    assert got["A"] == (2, ["financing", "drill or assay results"]) and got["B"] == (0, []) and got["C"][0] == 0
    assert sc.record_news(db, [row("A")], {"A": [{"title": "late news"}] * 5}, date(2026, 12, 1)) == 0  # the first run stands
    assert db.query(WatchPick).filter_by(symbol="A").one().articles == 2


def test_the_split_uses_the_lists_rule_and_leaves_out_picks_with_no_news_data(db):
    add_news_pick(db, "NEWS", articles=2, outcomes={"1": 0.5})
    add_news_pick(db, "FEW", articles=1, outcomes={"1": -0.2})         # one headline is not enough
    add_news_pick(db, "QUIET", articles=5, rel_volume=1.5, outcomes={"1": -0.1})  # news but low volume
    add_news_pick(db, "GONE", articles=3, outcomes={"1": "no_quote"})  # on the news, then no price
    add_pick(db, "OLD", outcomes={"1": 0.9})                           # saved before the news was kept
    out = sc.scorecard(db)
    one = out["horizons"][0]
    assert out["picks"] == 5 and out["with_news_data"] == 4
    assert one["settled"] == 5  # the totals still count every pick
    assert (one["on_news"]["settled"], one["on_news"]["up"], one["on_news"]["no_quote"]) == (2, 1, 1)
    assert one["on_news"]["average"] == pytest.approx((0.5 - 1.0) / 2)
    assert (one["no_news"]["settled"], one["no_news"]["up"]) == (2, 0) and one["no_news"]["average"] == pytest.approx(-0.15)
    assert one["on_news"]["worst"][0]["symbol"] == "GONE" and one["no_news"]["worst"][0]["symbol"] == "FEW"
    assert sc.scorecard(db)["horizons"][1]["on_news"]["share_up"] is None  # nothing measured at 5 days
