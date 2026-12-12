"""TFSA contribution room.

Room = every annual limit since you were first eligible
       - contributions (deposits into a TFSA)
       - contributions made before this app's records (you enter that number)
       + withdrawals made in earlier calendar years (they come back each January 1).
A withdrawal this year does NOT restore room yet.
"""
from datetime import date, datetime, timezone
from typing import Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

# CRA annual TFSA dollar limits. https://www.canada.ca/en/revenue-agency/services/tax/individuals/topics/tax-free-savings-account/contributions.html
# Add the new year each January. Years missing here are never guessed: see `limits_through`.
TFSA_ANNUAL_LIMITS: Dict[int, int] = {
    2009: 5000, 2010: 5000, 2011: 5000, 2012: 5000,
    2013: 5500, 2014: 5500, 2015: 10000, 2016: 5500,
    2017: 5500, 2018: 5500, 2019: 6000, 2020: 6000,
    2021: 6000, 2022: 6000, 2023: 6500, 2024: 7000,
    2025: 7000, 2026: 7000, 2027: 7500,
}

# (kind, amount, date)
Movement = Tuple[str, float, date]


def today_in_toronto(now: Optional[datetime] = None) -> date:
    """Today's date in Toronto. The server clock is UTC, which is already the next day from 7 pm
    Toronto time, and the TFSA year turns over at midnight there."""
    return (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/Toronto")).date()


def contribution_room(birth_year: int, today: date, movements: Iterable[Movement], other_used: float = 0.0) -> Dict:
    first_year = max(birth_year + 18, 2009)  # the TFSA began in 2009
    through = min(today.year, max(TFSA_ANNUAL_LIMITS))
    limits: List[Dict] = [{"year": y, "limit": TFSA_ANNUAL_LIMITS[y]} for y in range(first_year, through + 1)]

    contributions = withdrawals_restored = withdrawals_pending = 0.0
    for kind, amount, when in movements:
        if kind == "deposit":
            contributions += amount
        elif when.year < today.year:
            withdrawals_restored += amount
        else:
            withdrawals_pending += amount

    total_limit = float(sum(l["limit"] for l in limits))
    room = round(total_limit - other_used - contributions + withdrawals_restored, 2)
    return {
        "first_eligible_year": first_year,
        "years_eligible": len(limits),
        "annual_limits": limits,
        "limits_through": through,
        "limits_out_of_date": today.year > max(TFSA_ANNUAL_LIMITS),  # this year's limit is not in the table
        "total_limit": total_limit,
        "other_contributions": other_used,
        "contributions": round(contributions, 2),
        "withdrawals_restored": round(withdrawals_restored, 2),
        "withdrawals_pending": round(withdrawals_pending, 2),  # come back on January 1
        "contribution_room": room,
        "over_contributed_by": round(-room, 2) if room < 0 else 0.0,
    }
