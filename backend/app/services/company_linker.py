"""Company name to ticker linking. Ollama proposes names (CompanyAlias). New ones that Yahoo's search
confirms are approved at once; a human reviews the rest."""
import logging
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional, Pattern, Tuple

import yfinance as yf
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.sentiment import CompanyAlias

logger = logging.getLogger(__name__)

SYMBOL = re.compile(r'^[A-Z]{1,5}(\.[A-Z]{1,3})?$')  # AAPL, SHOP.TO
PLACEHOLDERS = {'NONE', 'NULL', 'NA'}  # what the model writes when it has no ticker. NA.TO still passes


def is_symbol(ticker: str) -> bool:
    return bool(SYMBOL.match(ticker)) and ticker not in PLACEHOLDERS
# Company names that are also ordinary words would match ordinary text, so a human decides.
# shortcut: a hand list; add to it when a wrong auto-approval shows up on the Aliases page.
EVERYDAY_WORDS = set(
    "american arm best block box canadian care energy first gap general global gold key life match "
    "national nice on open sea shell snap square target toast trade unity united zoom".split()
)

Matcher = Tuple[Pattern, Dict[str, str]]

# News says "Telus", not "TELUS Corporation": the legal ending is dropped before a name is searched for
LEGAL = re.compile(r'[,\s]+(corporation|corp|incorporated|inc|limited|ltd|plc|co|se|ag|nv|sa|llc|lp)\.?$', re.I)


def strip_legal(name: Optional[str]) -> str:
    return LEGAL.sub('', name or '').strip()


def ticker_base(symbol: str) -> Optional[str]:
    """The name news uses for a listing with an exchange suffix: XEQT for XEQT.TO.

    None when the symbol has no suffix, or the base is under 4 letters: a short base such as the
    "T" of T.TO would match every stray letter T.
    """
    base = symbol.upper().split('.')[0]
    return base if base != symbol.upper() and len(base) >= 4 else None


def build_matcher(db: Session) -> Optional[Matcher]:
    """Regex over every approved alias, built once per batch. None if nothing is approved."""
    by_alias = {a.alias: a.symbol for a in db.query(CompanyAlias).filter(CompanyAlias.status == 'approved')}
    if not by_alias:
        return None
    names = sorted(by_alias, key=len, reverse=True)  # "Apple Hospitality" before "Apple"
    pattern = re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(n) for n in names) + r')(?!\w)')
    return pattern, by_alias


def match_aliases(text: str, matcher: Matcher) -> Dict[str, str]:
    """Map symbol to 'company_name' for every approved alias found in text (case-sensitive)."""
    pattern, by_alias = matcher
    return {by_alias[m]: 'company_name' for m in pattern.findall(text)}


def find_companies(analyzer, text: str) -> List[Tuple[str, str]]:
    """Ask Ollama which companies the text names. Slow: never call it with a transaction open."""
    found = []
    for company in analyzer.extract_companies(text):
        name, ticker = company["name"], company["ticker"]
        if 2 <= len(name) <= 255 and is_symbol(ticker):
            found.append((name, ticker))
    return found


def is_confirmed(name: str, ticker: str) -> bool:
    """True if Yahoo's first stock or ETF for the name has this ticker, and its company name starts with it."""
    if len(name) < 3 or name.lower() in EVERYDAY_WORDS:
        return False
    try:
        quotes = yf.Search(name, max_results=5, news_count=0, timeout=10).quotes
    except Exception as e:  # unofficial API: any failure leaves the name for a human
        logger.warning(f"Yahoo search failed for {name!r}: {e}")
        return False
    first = next((q for q in quotes if q.get("quoteType") in ("EQUITY", "ETF")), None)
    if not first or first.get("symbol") != ticker:
        return False
    starts = re.compile(re.escape(name) + r"(?!\w)", re.IGNORECASE)
    return any(starts.match(first.get(key) or "") for key in ("longname", "shortname"))


def approve_confirmed(db: Session, proposals: List[Tuple[str, str]]) -> int:
    """Approve the new names Yahoo confirms. One request per name: call with no transaction open."""
    names = [name for name, ticker in proposals if is_confirmed(name, ticker)]
    if not names:
        return 0
    approved = db.query(CompanyAlias).filter(
        CompanyAlias.alias.in_(names), CompanyAlias.status == "pending"
    ).update(
        {"status": "approved", "source": "auto", "reviewed_at": datetime.now(timezone.utc)},
        synchronize_session=False,
    )
    db.commit()
    return approved


def store_proposals(db: Session, proposals: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """Store names as pending. Returns the ones not seen before.

    Nothing here is used for linking until it is approved. A name seen again,
    in any status, only has its seen_count raised. Row locks last until the caller
    commits, and a reviewer approving the same row waits on them, so commit right after.
    """
    new = []
    for name, ticker in proposals:
        existing = db.query(CompanyAlias).filter(CompanyAlias.alias == name).first()
        if not existing:
            try:
                with db.begin_nested():  # savepoint: a lost race must not undo the batch
                    db.add(CompanyAlias(alias=name, symbol=ticker))
                new.append((name, ticker))
                continue
            except IntegrityError:
                existing = db.query(CompanyAlias).filter(CompanyAlias.alias == name).one()
        existing.seen_count += 1
    return new


def propose_aliases(db: Session, analyzer, text: str) -> int:
    return len(store_proposals(db, find_companies(analyzer, text)))
