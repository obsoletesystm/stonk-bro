"""Score unprocessed raw_content with Ollama and link each item to the stocks it mentions."""
import logging
import re
from datetime import datetime, timezone
from typing import Dict, Optional, Pattern, Set

import requests
from sqlalchemy import String, cast, literal
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.alert import Alert
from app.models.news import NewsArticle
from app.models.portfolio import PortfolioHolding
from app.models.sentiment import ContentStockMention, RawContent, SourceType, Stock
from app.services.company_linker import approve_confirmed, build_matcher, find_companies, match_aliases, store_proposals, ticker_base

logger = logging.getLogger(__name__)

CASHTAG = re.compile(r'(?<![A-Za-z0-9$])\$([A-Z]{1,5})\b')
BARE_TICKER = re.compile(r'\b([A-Z]{2,5})\b')

# A news article is about the stocks its title or opening names. A name deeper in a long body is
# usually a passing mention, and the article's one sentiment score would be wrongly applied to it.
LEAD_CHARS = 300


def link_text(row: RawContent) -> str:
    """The text a stock must be named in for this item to be linked to it."""
    if row.source == SourceType.NEWS.value:
        return f"{row.title or ''}\n{(row.content or '')[:LEAD_CHARS]}".strip()
    return f"{row.title or ''}\n{row.content or ''}".strip()


def known_symbols(db: Session) -> Set[str]:
    """Symbols you chose to follow: holdings and alerts.

    Not the stocks table: it fills from any $CASHTAG, so one stray $AI would turn
    every plain "AI" in a headline into a stock.
    """
    symbols: Set[str] = set()
    for model in (PortfolioHolding, Alert):
        symbols.update(s for (s,) in db.query(model.symbol).distinct())
    return symbols


def extract_symbols(text: str, known: Set[str]) -> Dict[str, str]:
    """Map symbol to how it was found. A $CASHTAG always counts; a bare TICKER only if known.

    News says "XEQT", not "XEQT.TO", so a known symbol with an exchange suffix also matches its
    base (see ticker_base), unless the base is itself a known symbol.
    """
    found = {m: 'cashtag' for m in CASHTAG.findall(text)}
    lookup = {s: s for s in known}
    for s in known:
        base = ticker_base(s)
        if base and base not in lookup:
            lookup[base] = s
    for m in BARE_TICKER.findall(text):
        symbol = lookup.get(m)
        if symbol and symbol not in found:
            found[symbol] = 'ticker'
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


def publish_news(db: Session, limit: int = 500) -> int:
    """Copy collected news that mentions a stock into news_articles.

    The News page, sentiment summary and news alerts all read news_articles, and the
    RSS collector only writes raw_content. Runs after every batch, so it also catches
    rows processed before this existed. A row with no URL is skipped: an article needs one.
    """
    rows = (
        db.query(RawContent)
        .filter(
            RawContent.source == SourceType.NEWS.value,
            RawContent.processed == True,  # noqa: E712
            RawContent.url.isnot(None),
            RawContent.id.in_(db.query(ContentStockMention.content_id)),
            ~db.query(NewsArticle.id).filter(NewsArticle.article_id == literal('raw-') + cast(RawContent.id, String)).exists(),
        )
        .order_by(RawContent.collected_at.desc())
        .limit(limit)
        .all()
    )
    for row in rows:
        symbols = [
            s for (s,) in db.query(Stock.symbol)
            .join(ContentStockMention, ContentStockMention.stock_id == Stock.id)
            .filter(ContentStockMention.content_id == row.id)
        ]
        published = row.created_at or row.collected_at
        db.add(NewsArticle(
            article_id=f"raw-{row.id}",
            source="rss",
            title=(row.title or row.content)[:500],
            description=row.content[:1000] if row.title else None,
            url=row.url[:1000],
            author=row.author,
            published_at=published.replace(tzinfo=None),
            symbols=symbols,
            sentiment_label=row.sentiment_label,
            sentiment_score=row.sentiment_score,
            sentiment_confidence=row.sentiment_confidence,
            analyzed_at=row.processed_at.replace(tzinfo=None) if row.sentiment_label and row.processed_at else None,
        ))
    return len(rows)


def process_unprocessed(db: Session, analyzer, batch_size: int = 100, skip_names: Optional[Pattern] = None) -> Dict[str, int]:
    """
    Process up to batch_size unprocessed rows, newest first.

    A stock is a $CASHTAG, a known ticker, or an approved company alias. Only rows that
    mention one cost a scoring call. The rest are marked processed with no sentiment;
    news rows among them also get one call that proposes company names. Yahoo confirms new ones, a human audits the rest. If Ollama is unreachable the error is raised after saving the
    rows already done, so Celery retries and the failed row stays unprocessed. A bad
    answer from the model marks that one row processed without sentiment, so one
    poison row cannot block the queue.

    skip_names: news that names one of these companies does not get the company-name call. They are the watch list
    stocks, which must not become approved aliases and reach the Trending card.
    """
    rows = (
        db.query(RawContent)
        .filter(RawContent.processed == False)  # noqa: E712
        .order_by(RawContent.collected_at.desc())
        .with_for_update(skip_locked=True)  # two overlapping runs never take the same row
        .limit(batch_size)
        .all()
    )
    stats = {"processed": 0, "scored": 0, "no_stock": 0, "bad_answer": 0, "proposed": 0, "approved": 0, "published": 0}
    proposals = []  # written once at the end: a reviewer approving a name waits on its row lock
    known = known_symbols(db) if rows else set()
    matcher = build_matcher(db) if rows else None

    try:
        for row in rows:
            text = f"{row.title or ''}\n{row.content or ''}".strip()
            lead = link_text(row)
            symbols = extract_symbols(lead, known)
            if matcher:
                for symbol, kind in match_aliases(lead, matcher).items():
                    symbols.setdefault(symbol, kind)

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
            else:
                stats["no_stock"] += 1
                if row.source == SourceType.NEWS.value and not (skip_names and skip_names.search(lead)):  # news is low volume; Reddit would swamp Ollama
                    try:
                        proposals.extend(find_companies(analyzer, text))
                    except requests.RequestException:
                        raise
                    except (ValueError, KeyError, TypeError) as e:
                        logger.warning(f"Bad company answer for raw_content {row.id}: {e}")

            row.processed = True
            row.processed_at = datetime.now(timezone.utc)
            stats["processed"] += 1
    finally:
        new_names = store_proposals(db, proposals)
        stats["proposed"] = len(new_names)
        db.commit()
        # Also on a failed run: these names are never "new" again. After the commit: it calls Yahoo
        stats["approved"] = approve_confirmed(db, new_names)

    stats["published"] = publish_news(db)
    db.commit()
    return stats
