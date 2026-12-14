"""Company name to ticker linking. Ollama proposes names; a human approves them (CompanyAlias)."""
import logging
import re
from typing import Dict, List, Optional, Pattern, Tuple

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.sentiment import CompanyAlias

logger = logging.getLogger(__name__)

SYMBOL = re.compile(r'^[A-Z]{1,5}(\.[A-Z]{1,3})?$')  # AAPL, SHOP.TO
PLACEHOLDERS = {'NONE', 'NULL', 'NA'}  # what the model writes when it has no ticker. NA.TO still passes


def is_symbol(ticker: str) -> bool:
    return bool(SYMBOL.match(ticker)) and ticker not in PLACEHOLDERS

Matcher = Tuple[Pattern, Dict[str, str]]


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


def store_proposals(db: Session, proposals: List[Tuple[str, str]]) -> int:
    """Store names as pending. Returns new rows.

    Nothing here is used for linking until a human approves it. A name seen again,
    in any status, only has its seen_count raised. Row locks last until the caller
    commits, and a reviewer approving the same row waits on them, so commit right after.
    """
    new = 0
    for name, ticker in proposals:
        existing = db.query(CompanyAlias).filter(CompanyAlias.alias == name).first()
        if not existing:
            try:
                with db.begin_nested():  # savepoint: a lost race must not undo the batch
                    db.add(CompanyAlias(alias=name, symbol=ticker))
                new += 1
                continue
            except IntegrityError:
                existing = db.query(CompanyAlias).filter(CompanyAlias.alias == name).one()
        existing.seen_count += 1
    return new


def propose_aliases(db: Session, analyzer, text: str) -> int:
    return store_proposals(db, find_companies(analyzer, text))
