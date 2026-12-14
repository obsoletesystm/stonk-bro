import os
from unittest.mock import MagicMock, patch

import pytest

# Settings needs this to import; create_engine does not connect until used.
os.environ.setdefault("DATABASE_URL", "postgresql://stonk:stonk@localhost:5432/stonk")


@pytest.fixture(autouse=True)
def no_yahoo_search():
    """Company proposals are checked against Yahoo. Tests must not call it; they may set the answer."""
    with patch("app.services.company_linker.yf.Search", return_value=MagicMock(quotes=[])) as search:
        yield search
