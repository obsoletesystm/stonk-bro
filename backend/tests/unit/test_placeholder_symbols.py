"""A model with no ticker writes NONE and the like; those must not become aliases."""
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from app.schemas.company_alias import CompanyAliasApprove
from app.services.company_linker import find_companies


def test_placeholder_tickers_are_not_proposed():
    analyzer = MagicMock()
    analyzer.extract_companies.return_value = [
        {"name": f"Company {t}", "ticker": t} for t in ("NONE", "NULL", "NA", "NA.TO", "SHOP")]
    assert [t for _, t in find_companies(analyzer, "x")] == ["NA.TO", "SHOP"]


def test_a_stored_placeholder_cannot_be_approved():
    with pytest.raises(ValidationError):
        CompanyAliasApprove(symbol="none")
