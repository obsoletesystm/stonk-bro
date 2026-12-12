"""TFSA contribution room"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.portfolio import CashMovement, Portfolio
from app.services.tfsa import contribution_room, today_in_toronto

router = APIRouter()


@router.get("/room")
def get_contribution_room(
    birth_year: Optional[int] = Query(None, ge=1900, le=date.today().year, description="Default: the birth year saved on a TFSA portfolio"),
    other_contributions: Optional[float] = Query(None, ge=0, description="Default: the contributions saved on the TFSA portfolios, made before this app's records"),
    db: Session = Depends(get_db),
):
    """Contribution room from your TFSA portfolios' deposits and withdrawals plus the annual CRA limits.

    Only portfolios marked TFSA count. Birth year and earlier contributions come from those
    portfolios unless the query gives them. The answer says when this year's limit is missing
    from the table instead of guessing it.
    """
    portfolios = db.query(Portfolio).filter(Portfolio.is_tfsa == True).all()  # noqa: E712
    if birth_year is None:
        birth_year = next((p.birth_year for p in portfolios if p.birth_year), None)
    if birth_year is None:
        raise HTTPException(status_code=422, detail="No birth year is saved. Set it on the TFSA portfolio.")
    if other_contributions is None:
        other_contributions = float(sum(p.prior_contributions or 0 for p in portfolios))
    rows = (
        db.query(CashMovement.kind, CashMovement.amount, CashMovement.occurred_on)
        .join(Portfolio, Portfolio.id == CashMovement.portfolio_id)
        .filter(Portfolio.is_tfsa == True)  # noqa: E712
        .all()
    )
    return contribution_room(birth_year, today_in_toronto(), [(k, float(a), d) for k, a, d in rows], other_contributions)
