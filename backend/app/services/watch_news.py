"""Penny stock watch list, phase 2: news for the candidates.

See docs/penny-stock-watch-spec-2026-12-18.md. A candidate's own Yahoo feed is fetched into raw_content
keeping only items that name the company, and every news row of the last 48 hours is tested against the
candidate names. The links are kept in Redis, apart from the stock tags: nothing here writes
news_articles.symbols or content_stock_mentions, so the Trending card and the News page are unchanged.
Items are not scored: the page shows headlines, not sentiment, so a model call per item would buy nothing.
"""
import json
import logging
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Pattern
from urllib.parse import quote

import redis
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.sentiment import RawContent, SourceType
from app.services.company_linker import EVERYDAY_WORDS
from app.services.content_processor import link_text
from app.services.news_aggregator import HOLDING_FEED, get_news_aggregator

logger = logging.getLogger(__name__)

KEY = "watch:articles"  # {symbol: [raw_content ids]}, rebuilt by each link run
TTL = 5 * 24 * 3600  # as long as the scan
HOURS = 48
MIN_ARTICLES = 2  # distinct headlines for a stock to count as on the news
MIN_REL_VOLUME = 2.0
LEGAL = re.compile(r'[,\s]+(corporation|corp|incorporated|inc|limited|ltd|plc|co|se|ag|nv|sa|llc|lp)\.?$', re.I)

# Plain keyword lists, not a model: cheap and predictable. A headline gets every tag it has a keyword for.
CATALYSTS = {
    "financing": ("private placement", "financing", "offering", "bought deal", "warrants", "convertible", "debenture"),
    "drill or assay results": ("drill", "assay", "intercept", "g/t", "resource estimate"),
    "contract or partnership": ("contract", "partnership", "agreement", "collaboration", "purchase order"),
    "acquisition": ("acquisition", "acquire", "merger", "takeover", "buyout"),
    "regulatory or approval": ("fda", "approval", "approved", "clearance", "permit", "license"),
    "earnings": ("earnings", "quarterly", "fiscal", "revenue"),
    "halt or resume": ("halt", "resume trading", "cease trade"),
}


def search_name(name: Optional[str]) -> Optional[Pattern]:
    """A pattern for the company's name in text, without the legal suffix. None for a name too short or too
    ordinary to match safely ("Global", "Gold"): it would link news about anything."""
    short = LEGAL.sub('', name or '').strip()
    if len(short) < 4 or short.lower() in EVERYDAY_WORDS:
        return None
    return re.compile(r'(?<!\w)' + re.escape(short) + r'(?!\w)', re.I)


def candidates(rows: List[dict]) -> Dict[str, Pattern]:
    patterns = {r["symbol"]: search_name(r.get("name")) for r in rows}
    return {symbol: p for symbol, p in patterns.items() if p}


def combined(rows: List[dict]) -> Optional[Pattern]:
    """One pattern for any candidate's name, or None when there are none."""
    names = [p.pattern for p in candidates(rows).values()]
    return re.compile("|".join(names), re.I) if names else None


def fetch(db: Session, rows: List[dict]) -> dict:
    """Fetch each candidate's Yahoo feed, in a call of its own so the candidates' items are kept by name."""
    feeds = [
        {"url": HOLDING_FEED.format(quote(symbol)), "name": f"Yahoo Finance - {symbol}", "company": pattern}
        for symbol, pattern in candidates(rows).items()
    ]
    results = get_news_aggregator().parse_multiple_feeds(db=db, feeds=feeds)
    return {"feeds": len(feeds), "new": sum(s.get("articles_scraped", 0) for s in results.values())}


def link(db: Session, rows: List[dict], client: Optional[redis.Redis] = None, now: Optional[datetime] = None) -> int:
    """Link each candidate to the news rows of the last 48 hours that name it. Returns the links made.

    shortcut: reads every news row of 48 hours (a few hundred) against 60 patterns; index or pre-filter past tens of thousands.
    """
    client = client or redis.from_url(settings.REDIS_URL)
    patterns = candidates(rows)
    published = func.coalesce(RawContent.created_at, RawContent.collected_at)
    query = db.query(RawContent.id, RawContent.source, RawContent.title, RawContent.content).filter(
        RawContent.source == SourceType.NEWS.value,
        RawContent.url.isnot(None),
        published >= (now or datetime.utcnow()) - timedelta(hours=HOURS),
    )
    found: Dict[str, List[int]] = {}
    for row in query:
        text = link_text(row)
        for symbol, pattern in patterns.items():
            if pattern.search(text):
                found.setdefault(symbol, []).append(row.id)
    client.set(KEY, json.dumps(found), ex=TTL)
    return sum(len(ids) for ids in found.values())


def articles(db: Session, client: Optional[redis.Redis] = None) -> Dict[str, List[dict]]:
    """Each candidate's linked articles, newest first. Empty when nothing is stored or Redis cannot be read."""
    try:
        raw = (client or redis.from_url(settings.REDIS_URL)).get(KEY)
    except redis.RedisError as e:
        logger.warning(f"Could not read the watch articles: {e}")
        return {}
    found = json.loads(raw) if raw else {}
    ids = {i for linked in found.values() for i in linked}
    if not ids:
        return {}
    rows = {
        r.id: {"title": r.title or "", "url": r.url, "published_at": r.created_at or r.collected_at}
        for r in db.query(RawContent.id, RawContent.title, RawContent.url, RawContent.created_at, RawContent.collected_at)
        .filter(RawContent.id.in_(ids))
    }
    return {
        symbol: sorted((rows[i] for i in linked if i in rows), key=lambda a: a["published_at"], reverse=True)
        for symbol, linked in found.items()
    }


# A keyword starts a word, so "drill" finds "drilling" and "halt" does not find "asphalt".
TAG_PATTERNS = {tag: re.compile(r'\b(?:' + '|'.join(map(re.escape, words)) + ')', re.I) for tag, words in CATALYSTS.items()}


def on_news(articles: int, rel_volume: float) -> bool:
    """The list's rule: enough distinct headlines and enough trading. The scorecard splits its picks the same way."""
    return articles >= MIN_ARTICLES and rel_volume >= MIN_REL_VOLUME


def tags(title: str) -> List[str]:
    return [tag for tag, pattern in TAG_PATTERNS.items() if pattern.search(title)]


def summarize(items: List[dict]) -> dict:
    """The article count, catalyst tags and two newest headlines for one candidate's articles, newest first.

    The same headline from two feeds counts once.
    """
    distinct: Dict[str, dict] = {}
    for item in items:
        distinct.setdefault(item["title"].strip().lower(), item)
    found = {t for item in distinct.values() for t in tags(item["title"])}
    catalysts = [t for t in CATALYSTS if t in found] or (["other"] if distinct else [])
    return {"articles": len(distinct), "catalysts": catalysts, "latest": list(distinct.values())[:2]}
