"""Audit queue for company name to ticker mappings"""
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.sentiment import CompanyAlias
from app.schemas.company_alias import CompanyAliasApprove, CompanyAliasCreate, CompanyAliasResponse

router = APIRouter()

def _get(db: Session, alias_id: int) -> CompanyAlias:
    alias = db.get(CompanyAlias, alias_id)
    if not alias:
        raise HTTPException(status_code=404, detail=f"Alias {alias_id} not found")
    return alias


def _review(db: Session, alias: CompanyAlias, status: str) -> CompanyAlias:
    alias.status = status
    alias.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(alias)
    return alias


@router.get("/", response_model=List[CompanyAliasResponse])
def list_aliases(
    status: str = Query("pending", pattern="^(pending|approved|rejected)$"),
    limit: int = Query(100, le=500),
    db: Session = Depends(get_db),
):
    """List aliases by status. Pending comes most-seen first: audit the biggest ones first."""
    return (
        db.query(CompanyAlias)
        .filter(CompanyAlias.status == status)
        .order_by(CompanyAlias.seen_count.desc(), CompanyAlias.id)
        .limit(limit)
        .all()
    )


@router.post("/", response_model=CompanyAliasResponse, status_code=201)
def add_alias(body: CompanyAliasCreate, db: Session = Depends(get_db)):
    """Add an approved alias by hand. An existing alias is overwritten and approved."""
    alias = db.query(CompanyAlias).filter(CompanyAlias.alias == body.alias).first()
    if alias:
        alias.symbol = body.symbol
    else:
        alias = CompanyAlias(alias=body.alias, symbol=body.symbol, source="manual")
        db.add(alias)
    return _review(db, alias, "approved")


@router.post("/{alias_id}/approve", response_model=CompanyAliasResponse)
def approve_alias(alias_id: int, body: CompanyAliasApprove = Body(default_factory=CompanyAliasApprove), db: Session = Depends(get_db)):
    """Approve a proposal, optionally fixing its symbol. Applies to content processed from now on."""
    alias = _get(db, alias_id)
    if body.symbol:
        alias.symbol = body.symbol
    return _review(db, alias, "approved")


@router.post("/{alias_id}/reject", response_model=CompanyAliasResponse)
def reject_alias(alias_id: int, db: Session = Depends(get_db)):
    """Reject a proposal. It stays on file so Ollama proposing it again does not re-queue it."""
    return _review(db, _get(db, alias_id), "rejected")
