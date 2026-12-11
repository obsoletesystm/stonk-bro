"""Company alias schemas"""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.company_linker import SYMBOL


def _symbol(v: str) -> str:
    v = v.strip().upper()
    if not SYMBOL.match(v):
        raise ValueError("symbol must look like AAPL or SHOP.TO")
    return v


class CompanyAliasCreate(BaseModel):
    alias: str = Field(..., min_length=2, max_length=255)
    symbol: str

    _check = field_validator("symbol")(_symbol)


class CompanyAliasApprove(BaseModel):
    symbol: Optional[str] = None  # set to correct a wrong proposal while approving

    _check = field_validator("symbol")(lambda v: v if v is None else _symbol(v))


class CompanyAliasResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    alias: str
    symbol: str
    status: str
    source: str
    seen_count: int
    created_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
