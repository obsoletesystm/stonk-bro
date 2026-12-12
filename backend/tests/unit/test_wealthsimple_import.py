"""Wealthsimple activity export import, on made-up rows in the export's real column layout."""
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.schemas.portfolio import HoldingCreate
from app.services.portfolio_service import PortfolioService
from app.core.db import Base
from app.models.portfolio import CashMovement, Portfolio, PortfolioHolding, Transaction
from app.services.wealthsimple_import import import_activities

HEADER = ("effective_date,effective_time,settlement_date,account_id,account_name,account_type,activity_type,"
          "activity_sub_type,description,direction,symbol,name,currency,quantity,unit_price,commission,net_cash_amount\n")


def row(date="2026-10-19", time="08:30:48", kind="Trade", sub="BUY", symbol="XEQT", cur="CAD", qty="2", price="45.5",
        fee="0", net="-91", account="ACC1"):
    return f"{date},{time},,{account},TFSA,TFSA,{kind},{sub},d,LONG,{symbol},n,{cur},{qty},{price},{fee},{net}\n"


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[Portfolio.__table__, PortfolioHolding.__table__, Transaction.__table__, CashMovement.__table__])
    session = sessionmaker(bind=engine)()
    session.add(Portfolio(name="t"))
    session.commit()
    yield session
    session.close()


def run(db, body, dry_run=False):
    return import_activities(db, 1, HEADER + body, dry_run)


def test_canadian_buys_become_tsx_holdings(db):
    r = run(db, row() + row(symbol="T", qty="5", price="12.75"))
    assert (r["imported"], r["skipped"], r["failed"]) == (2, {}, [])
    held = {h.symbol: (h.shares, h.average_cost) for h in db.query(PortfolioHolding)}
    assert held == {"XEQT.TO": (2, 45.5), "T.TO": (5, 12.75)}


def deposit(date="2026-10-14", time="16:09:07", amount="100", sub="E_TRFIN", kind="MoneyMovement"):
    return row(date=date, time=time, kind=kind, sub=sub, symbol="", qty=amount, price="", fee="", net=amount)


def test_etransfers_in_are_saved_as_deposits_and_not_imported_twice(db):
    r = run(db, deposit() + deposit(date="2026-10-24", amount="200"))
    assert (r["imported_deposits"], r["imported"]) == (2, 0)
    assert [(m.kind, m.amount) for m in db.query(CashMovement).order_by(CashMovement.occurred_on)] == [("deposit", 100), ("deposit", 200)]
    again = run(db, deposit() + deposit(date="2026-10-24", amount="200"))
    assert (again["imported_deposits"], again["already_imported"]) == (0, 2)
    assert db.query(CashMovement).count() == 2


def test_other_money_movements_are_skipped_not_guessed(db):
    r = run(db, deposit(sub="WITHDRAWAL") + deposit(amount="-50"))
    assert r["imported_deposits"] == 0
    assert r["skipped"] == {"MoneyMovement WITHDRAWAL": 1, "MoneyMovement E_TRFIN (not a deposit)": 1}


def test_dry_run_lists_deposits_and_saves_nothing(db):
    r = run(db, deposit(), dry_run=True)
    assert r["deposits_to_import"] == [{"date": "2026-10-14", "amount": 100.0}]
    assert db.query(CashMovement).count() == 0


def test_usd_stays_bare_and_other_currencies_are_skipped(db):
    r = run(db, row(symbol="AAPL", cur="USD") + row(symbol="X", cur="EUR"))
    assert r["imported"] == 1 and r["skipped"] == {"unsupported trade (EUR)": 1}
    assert db.query(PortfolioHolding).one().symbol == "AAPL"


def test_dotted_symbols_are_written_the_way_yahoo_wants_them(db):
    r = run(db, row(symbol="REI.UN") + row(symbol="RCI.B") + row(symbol="ABC.TO") + row(symbol="BRK.B", cur="USD"),
            dry_run=True)
    assert sorted(t["symbol"] for t in r["to_import"]) == ["ABC.TO", "BRK-B", "RCI-B.TO", "REI-UN.TO"]


def test_dry_run_saves_nothing_and_lists_what_would_be_added(db):
    r = run(db, row(), dry_run=True)
    assert r["to_import"] == [{"date": "2026-10-19", "symbol": "XEQT.TO", "type": "buy", "shares": 2.0, "price": 45.5}]
    assert db.query(Transaction).count() == 0


def test_importing_the_same_file_twice_adds_nothing(db):
    run(db, row())
    again = run(db, row())
    assert (again["imported"], again["already_imported"]) == (0, 1)
    assert db.query(PortfolioHolding).one().shares == 2


def test_two_identical_rows_in_one_file_are_two_trades(db):
    assert run(db, row() + row())["imported"] == 2
    assert db.query(PortfolioHolding).one().shares == 4


def test_a_later_export_only_adds_the_new_rows(db):
    run(db, row())
    r = run(db, row() + row(date="2026-11-09", qty="3", net="-136.5"))
    assert (r["imported"], r["already_imported"]) == (1, 1)


def test_sells_run_oldest_first_and_oversells_are_reported(db):
    r = run(db, row(date="2026-11-01", sub="SELL", qty="1", net="45") + row(date="2026-10-19", qty="2") + row(date="2026-11-02", sub="SELL", qty="5"))
    assert r["imported"] == 2
    assert len(r["failed"]) == 1 and "Insufficient shares" in r["failed"][0]
    assert db.query(PortfolioHolding).one().shares == 1


def test_rejects_other_files_and_multiple_accounts(db):
    with pytest.raises(HTTPException) as e:
        import_activities(db, 1, "a,b\n1,2\n", True)
    assert e.value.status_code == 400 and "Missing columns" in e.value.detail
    with pytest.raises(HTTPException) as e:
        run(db, row() + row(account="ACC2", time="09:00:00"))
    assert "2 accounts" in e.value.detail


def test_unknown_portfolio_is_404(db):
    with pytest.raises(HTTPException) as e:
        import_activities(db, 99, HEADER + row(), True)
    assert e.value.status_code == 404


def test_a_removed_holding_comes_back_on_reimport_without_duplicate_transactions(db):
    both = row() + row(symbol="T", qty="5", price="12.75")
    run(db, both)
    db.query(PortfolioHolding).filter(PortfolioHolding.symbol == "T.TO").delete()
    db.commit()
    r = run(db, both)
    assert (r["imported"], r["restored_symbols"], r["not_restored_symbols"]) == (1, ["T.TO"], [])
    assert {h.symbol: h.shares for h in db.query(PortfolioHolding)} == {"XEQT.TO": 2, "T.TO": 5}
    assert db.query(Transaction).filter(Transaction.symbol == "T.TO").count() == 1
    assert db.query(Transaction).filter(Transaction.symbol == "XEQT.TO").count() == 1


def test_dry_run_shows_the_removed_holding_but_changes_nothing(db):
    run(db, row())
    db.query(PortfolioHolding).delete()
    db.commit()
    r = run(db, row(), dry_run=True)
    assert [t["symbol"] for t in r["to_import"]] == ["XEQT.TO"]
    assert db.query(Transaction).count() == 1 and db.query(PortfolioHolding).count() == 0


def test_a_position_sold_to_zero_stays_zero_on_reimport(db):
    body = row() + row(date="2026-10-20", sub="SELL", qty="2", net="91")
    run(db, body)
    assert db.query(PortfolioHolding).count() == 0
    r = run(db, body)
    assert (r["imported"], r["already_imported"], r["restored_symbols"], r["not_restored_symbols"]) == (0, 2, [], [])
    assert db.query(PortfolioHolding).count() == 0 and db.query(Transaction).count() == 2


def history(db):
    return sorted((t.transaction_date.day, t.transaction_type.value) for t in db.query(Transaction))


def test_a_later_export_does_not_erase_the_history_of_a_sold_out_symbol(db):
    run(db, row(date="2026-10-01") + row(date="2026-10-02", sub="SELL", net="91"))
    r = run(db, row(date="2026-10-03", qty="3"))
    assert (r["imported"], r["failed"]) == (1, [])
    assert history(db) == [(1, "buy"), (2, "sell"), (3, "buy")]
    assert db.query(PortfolioHolding).one().shares == 3


def test_an_overlapping_export_keeps_the_sell_whose_buy_it_does_not_have(db):
    sell = row(date="2026-10-02", sub="SELL", net="91")
    run(db, row(date="2026-10-01") + sell)
    r = run(db, sell + row(date="2026-10-03", qty="3"))
    assert (r["imported"], r["failed"]) == (1, [])
    assert history(db) == [(1, "buy"), (2, "sell"), (3, "buy")]


def test_a_removed_holding_is_not_replayed_from_part_of_its_history(db):
    run(db, row(date="2026-10-01", qty="5") + row(date="2026-10-02", sub="SELL", net="91"))
    db.query(PortfolioHolding).delete()
    db.commit()
    r = run(db, row(date="2026-10-02", sub="SELL", net="91"))
    assert (r["imported"], r["restored_symbols"], r["failed"]) == (0, [], [])
    assert history(db) == [(1, "buy"), (2, "sell")]


def test_a_sell_of_hand_added_shares_is_not_replayed_and_lost(db):
    PortfolioService.create_holding(db, HoldingCreate(portfolio_id=1, symbol="XEQT.TO", shares=4, average_cost=10))
    body = row(date="2026-10-01", sub="SELL", net="91") + row(date="2026-10-02", qty="5")
    run(db, body)
    db.query(PortfolioHolding).delete()
    db.commit()
    r = run(db, body)
    assert (r["imported"], r["restored_symbols"], r["failed"]) == (0, [], [])
    assert history(db) == [(1, "sell"), (2, "buy")]


def test_an_earlier_buy_missing_from_the_file_is_not_erased(db):
    later = row(date="2026-10-02", qty="2")
    run(db, row(date="2026-10-01", qty="5") + later)
    db.query(PortfolioHolding).delete()
    db.commit()
    r = run(db, later)
    assert (r["imported"], r["restored_symbols"], r["not_restored_symbols"]) == (0, [], ["XEQT.TO"])
    assert history(db) == [(1, "buy"), (2, "buy")]


def test_a_buy_on_top_of_hand_added_shares_is_warned_about(db):
    PortfolioService.create_holding(db, HoldingCreate(portfolio_id=1, symbol="XEQT.TO", shares=4, average_cost=10))
    assert run(db, row(qty="4"), dry_run=True)["untracked_symbols"] == ["XEQT.TO"]
    assert run(db, row(sub="SELL", qty="1"), dry_run=True)["untracked_symbols"] == []  # a sell adds nothing


def test_a_buy_on_top_of_imported_shares_is_not_warned_about(db):
    run(db, row())
    assert run(db, row() + row(date="2026-11-09", qty="3"), dry_run=True)["untracked_symbols"] == []
