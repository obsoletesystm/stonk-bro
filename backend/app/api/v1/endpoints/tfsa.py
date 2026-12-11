"""TFSA contribution room"""
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.portfolio import CashMovement, Portfolio
from app.services.tfsa import contribution_room

router = APIRouter()


@router.get("/room")
def get_contribution_room(
    birth_year: int = Query(..., ge=1900, le=date.today().year),
    other_contributions: float = Query(0, ge=0, description="TFSA contributions made before this app's records, net of room already restored"),
    db: Session = Depends(get_db),
):
    """Contribution room from your TFSA portfolios' deposits and withdrawals plus the annual CRA limits.

    Only portfolios marked TFSA count. The answer says when this year's limit is missing from the
    table instead of guessing it.
    """
    rows = (
        db.query(CashMovement.kind, CashMovement.amount, CashMovement.occurred_on)
        .join(Portfolio, Portfolio.id == CashMovement.portfolio_id)
        .filter(Portfolio.is_tfsa == True)  # noqa: E712
        .all()
    )
    return contribution_room(birth_year, date.today(), [(k, float(a), d) for k, a, d in rows], other_contributions)
