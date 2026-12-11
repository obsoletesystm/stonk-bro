"""Score unprocessed raw_content with Ollama and link each item to the stocks it mentions."""
import logging
import re
from datetime import datetime, timezone
from typing import Dict, Set

import requests
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.alert import Alert
from app.models.portfolio import PortfolioHolding
from app.models.sentiment import ContentStockMention, RawContent, Stock

logger = logging.getLogger(__name__)

CASHTAG = re.compile(r'(?<![A-Za-z0-9$])\$([A-Z]{1,5})\b')
BARE_TICKER = re.compile(r'\b([A-Z]{2,5})\b')


def known_symbols(db: Session) -> Set[str]:
    """Symbols we already care about: seen stocks, holdings and alerts."""
    symbols: Set[str] = set()
    for model in (Stock, PortfolioHolding, Alert):
        symbols.update(s for (s,) in db.query(model.symbol).distinct())
    return symbols


def extract_symbols(text: str, known: Set[str]) -> Dict[str, str]:
    """Map symbol to how it was found. A $CASHTAG always counts; a bare TICKER only if known."""
    found = {m: 'cashtag' for m in CASHTAG.findall(text)}
    for m in BARE_TICKER.findall(text):
        if m in known and m not in found:
            found[m] = 'ticker'
    return found


def _get_or_create_stock(db: Session, symbol: str) -> Stock:
    stock = db.query(Stock).filter(Stock.symbol == symbol).first()
    if stock:
        return stock
    try:
        with db.begin_nested():  # savepoint: a lost race must not undo the batch
            stock = Stock(symbol=symbol)
            db.add(stock)
        return stock
    except IntegrityError:
        return db.query(Stock).filter(Stock.symbol == symbol).one()


def _link(db: Session, row: RawContent, symbols: Dict[str, str]) -> None:
    for symbol, kind in symbols.items():
        stock = _get_or_create_stock(db, symbol)
        exists = db.query(ContentStockMention).filter_by(content_id=row.id, stock_id=stock.id).first()
        if not exists:
            db.add(ContentStockMention(content_id=row.id, stock_id=stock.id, mention_type=kind))


def process_unprocessed(db: Session, analyzer, batch_size: int = 100) -> Dict[str, int]:
    """
    Process up to batch_size unprocessed rows, newest first.

    Only rows that mention a stock cost an Ollama call. The rest are marked processed
    with no sentiment. If Ollama is unreachable the error is raised after saving the
    rows already done, so Celery retries and the failed row stays unprocessed. A bad
    answer from the model marks that one row processed without sentiment, so one
    poison row cannot block the queue.
    """
    rows = (
        db.query(RawContent)
        .filter(RawContent.processed == False)  # noqa: E712
        .order_by(RawContent.collected_at.desc())
        .with_for_update(skip_locked=True)  # two overlapping runs never take the same row
        .limit(batch_size)
        .all()
    )
    stats = {"processed": 0, "scored": 0, "no_stock": 0, "bad_answer": 0}
    known = known_symbols(db) if rows else set()

    try:
        for row in rows:
            text = f"{row.title or ''}\n{row.content or ''}".strip()
            symbols = extract_symbols(text, known)

            if symbols:
                try:
                    sentiment = analyzer.analyze_text(text)
                    row.sentiment_label = sentiment['label']
                    row.sentiment_score = sentiment['normalized_score']
                    row.sentiment_confidence = sentiment['confidence']
                    stats["scored"] += 1
                except requests.RequestException:
                    raise
                except (ValueError, KeyError, TypeError) as e:
                    logger.warning(f"Bad sentiment answer for raw_content {row.id}: {e}")
                    stats["bad_answer"] += 1
                _link(db, row, symbols)
                known.update(symbols)
            else:
                stats["no_stock"] += 1

            row.processed = True
            row.processed_at = datetime.now(timezone.utc)
            stats["processed"] += 1
    finally:
        db.commit()

    return stats
