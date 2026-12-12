"""Import a Wealthsimple activity export (CSV): buys and sells, and e-transfer deposits."""
import csv
import io
from collections import Counter
from datetime import datetime
from itertools import accumulate
from typing import Dict, List
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.portfolio import CashMovement, Portfolio, PortfolioHolding, Transaction, TransactionType
from app.schemas.portfolio import TransactionCreate
from app.services.portfolio_service import CAD_SUFFIXES, PortfolioService

TZ = ZoneInfo("America/Toronto")
REQUIRED = {"effective_date", "effective_time", "account_id", "activity_type", "activity_sub_type",
            "symbol", "currency", "quantity", "unit_price", "commission", "net_cash_amount"}
TRADES = {"BUY": TransactionType.BUY, "SELL": TransactionType.SELL}
PREFIX = "wealthsimple:"


def _symbol(symbol: str, currency: str):
    """The export has no exchange. CAD means a TSX name (Yahoo wants .TO), USD is a US listing.
    Yahoo writes share classes and units with a dash: REI.UN is REI-UN.TO."""
    if currency == "CAD":
        base, dot, last = symbol.rpartition(".")
        if dot and f".{last}".upper() in CAD_SUFFIXES:
            return f"{base.replace('.', '-')}.{last}"
        return f"{symbol.replace('.', '-')}.TO"
    if currency == "USD":
        return symbol.replace(".", "-")
    return None


def parse(csv_text: str):
    """Return (trades oldest first, deposits oldest first, skipped reason counts). Each row
    carries a key that identifies it in the export, so importing the same file twice adds nothing.

    A deposit is an incoming Interac e-Transfer (E_TRFIN). Other money movements, such as
    withdrawals or transfers between your own accounts, are skipped and counted: their
    formats are not known, so they are not guessed."""
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("﻿")))
    missing = REQUIRED - set(reader.fieldnames or [])
    if missing:
        raise HTTPException(status_code=400, detail=f"Not a Wealthsimple activity export. Missing columns: {', '.join(sorted(missing))}")

    trades, deposits, skipped, seen = [], [], Counter(), Counter()
    for row in reader:
        if row["activity_type"] == "MoneyMovement" and row["activity_sub_type"] == "E_TRFIN":
            try:
                amount = float(row["net_cash_amount"])
                when = datetime.strptime(f"{row['effective_date']} {row['effective_time']}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
            except ValueError:
                skipped["unreadable row"] += 1
                continue
            if amount <= 0:
                skipped["MoneyMovement E_TRFIN (not a deposit)"] += 1
                continue
            key = f"{PREFIX}{row['account_id']}|{when.isoformat()}|E_TRFIN|{amount:.2f}"
            seen[key] += 1
            deposits.append({"key": f"{key}#{seen[key]}", "account": row["account_id"], "amount": amount, "date": when})
            continue
        kind = TRADES.get(row["activity_sub_type"]) if row["activity_type"] == "Trade" else None
        if not kind:
            skipped[f"{row['activity_type']} {row['activity_sub_type']}".strip()] += 1
            continue
        symbol = _symbol(row["symbol"].strip(), row["currency"])
        try:
            shares, price = float(row["quantity"]), float(row["unit_price"])
            fees = float(row["commission"] or 0)
            when = datetime.strptime(f"{row['effective_date']} {row['effective_time']}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
        except ValueError:
            skipped["unreadable row"] += 1
            continue
        if not symbol or not row["symbol"].strip() or shares <= 0 or price <= 0:
            skipped[f"unsupported trade ({row['currency'] or 'no currency'})"] += 1
            continue
        key = f"{PREFIX}{row['account_id']}|{when.isoformat()}|{row['activity_sub_type']}|{row['symbol']}|{row['quantity']}|{row['net_cash_amount']}"
        seen[key] += 1  # two identical rows in one file are two trades
        trades.append({"key": f"{key}#{seen[key]}", "account": row["account_id"], "symbol": symbol,
                       "type": kind, "shares": shares, "price": price, "fees": fees, "date": when})

    accounts = {t["account"] for t in trades + deposits}
    if len(accounts) > 1:
        raise HTTPException(status_code=400, detail=f"The file has {len(accounts)} accounts. Export one account at a time.")
    return sorted(trades, key=lambda t: t["date"]), sorted(deposits, key=lambda d: d["date"]), dict(skipped)


def import_activities(db: Session, portfolio_id: int, csv_text: str, dry_run: bool) -> Dict:
    if not db.get(Portfolio, portfolio_id):
        raise HTTPException(status_code=404, detail=f"Portfolio {portfolio_id} not found")

    trades, deposits, skipped = parse(csv_text)
    have = {n for (n,) in db.query(Transaction.notes).filter(
        Transaction.portfolio_id == portfolio_id, Transaction.notes.like(f"{PREFIX}%"))}
    # A symbol in the file with no holding may have been removed by hand. Its imported transactions are then
    # replayed from the file, so the holding comes back and no transaction is counted twice.
    held = {h for (h,) in db.query(PortfolioHolding.symbol).filter(PortfolioHolding.portfolio_id == portfolio_id)}
    gone = {t["symbol"] for t in trades} - held
    in_file = {t["key"] for t in trades}
    past = {}
    if gone:
        for t in db.query(Transaction).filter(
                Transaction.portfolio_id == portfolio_id, Transaction.notes.like(f"{PREFIX}%"),
                Transaction.symbol.in_(gone)):
            past.setdefault(t.symbol, []).append(t)
    # Replaying deletes first, so only do it when nothing can be lost: the file holds every imported
    # transaction of the symbol, they leave shares over (a sold-out symbol has nothing to bring back), and
    # no sell in the replay comes before the shares it sells (they may have been added by hand).

    def signed(kind, shares):
        return shares if kind == TransactionType.BUY else -shares

    def replays(symbol):
        running = accumulate(signed(t["type"], t["shares"]) for t in trades if t["symbol"] == symbol)
        return all(round(n, 6) >= 0 for n in running)

    removed = {symbol for symbol, rows in past.items()
               if round(sum(signed(t.transaction_type, t.shares) for t in rows), 6) > 0}
    restored = {symbol for symbol in removed
                if all(t.notes in in_file for t in past[symbol]) and replays(symbol)}
    stale = [t for symbol in restored for t in past[symbol]]
    have -= {t.notes for t in stale}
    have |= {n for (n,) in db.query(CashMovement.notes).filter(
        CashMovement.portfolio_id == portfolio_id, CashMovement.notes.like(f"{PREFIX}%"))}
    new = [t for t in trades if t["key"] not in have]
    new_deposits = [d for d in deposits if d["key"] not in have]
    # A deposit already entered by hand (same date and amount) is the same money: do not add it twice.
    # Each hand-entered row covers one file row, so two real deposits on one day still count twice.
    by_hand = Counter((m.occurred_on, round(m.amount, 2)) for m in db.query(CashMovement).filter(
        CashMovement.portfolio_id == portfolio_id, CashMovement.kind == "deposit",
        CashMovement.notes.is_(None) | ~CashMovement.notes.like(f"{PREFIX}%")))
    matched_by_hand = 0
    kept = []
    for d in new_deposits:
        slot = (d["date"].date(), round(d["amount"], 2))
        if by_hand[slot] > 0:
            by_hand[slot] -= 1
            matched_by_hand += 1
        else:
            kept.append(d)
    new_deposits = kept
    # A holding with more shares than its transactions explain was added or edited by hand. Buys in the file
    # are added on top, which counts them twice if they are those same shares.
    bought = {t["symbol"] for t in new if t["type"] == TransactionType.BUY}
    net = Counter()
    for t in db.query(Transaction).filter(Transaction.portfolio_id == portfolio_id, Transaction.symbol.in_(bought)):
        net[t.symbol] += t.shares if t.transaction_type == TransactionType.BUY else -t.shares
    untracked = sorted(h.symbol for h in db.query(PortfolioHolding).filter(
        PortfolioHolding.portfolio_id == portfolio_id, PortfolioHolding.symbol.in_(bought))
        if round(float(h.shares) - float(net[h.symbol]), 6) > 0)
    preview = [{"date": t["date"].date().isoformat(), "symbol": t["symbol"], "type": t["type"].value,
                "shares": t["shares"], "price": t["price"]} for t in new]
    result = {"dry_run": dry_run, "to_import": preview,
              "deposits_to_import": [{"date": d["date"].date().isoformat(), "amount": d["amount"]} for d in new_deposits],
              "already_imported": len(trades) - len(new) + len(deposits) - len(new_deposits) - matched_by_hand,
              "deposits_already_entered_by_hand": matched_by_hand,
              "restored_symbols": sorted(restored),
              "not_restored_symbols": sorted(removed - restored),
              "untracked_symbols": untracked,
              "skipped": skipped, "imported": 0, "imported_deposits": 0, "failed": []}
    if dry_run:
        return result

    for d in new_deposits:
        db.add(CashMovement(portfolio_id=portfolio_id, kind="deposit", amount=d["amount"],
                            occurred_on=d["date"].date(), notes=d["key"]))
        result["imported_deposits"] += 1
    for t in stale:
        db.delete(t)
    db.commit()

    for t in new:  # oldest first, so a sell finds its shares
        try:
            PortfolioService.create_transaction(db, TransactionCreate(
                portfolio_id=portfolio_id, symbol=t["symbol"], transaction_type=t["type"], shares=t["shares"],
                price_per_share=t["price"], fees=t["fees"], transaction_date=t["date"], notes=t["key"]))
            result["imported"] += 1
        except HTTPException as e:
            result["failed"].append(f"{t['date'].date()} {t['type'].value} {t['symbol']}: {e.detail}")
    return result
