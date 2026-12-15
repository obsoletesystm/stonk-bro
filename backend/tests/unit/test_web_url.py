"""Feed links become clickable, so only http(s) addresses are kept."""
from unittest.mock import MagicMock

import pytest

from app.services.raw_content_store import save_raw_content
from app.utils.text import web_url


@pytest.mark.parametrize("value, kept", [
    ("https://example.com/a?b=1", "https://example.com/a?b=1"),
    ("  http://example.com/a ", "http://example.com/a"),
    ("HTTPS://EXAMPLE.COM", "HTTPS://EXAMPLE.COM"),
    ("javascript:alert(1)", None),
    ("  JavaScript:alert(1)", None),
    ("data:text/html,<script>1</script>", None),
    ("//example.com/a", None),
    ("/relative/path", None),
    ("", None),
    (None, None),
])
def test_only_http_and_https_links_are_kept(value, kept):
    assert web_url(value) == kept


@pytest.mark.parametrize("url, stored", [("https://example.com/a", "https://example.com/a"), ("javascript:alert(1)", None)])
def test_a_collected_item_is_stored_with_a_web_link_or_none(url, stored):
    db = MagicMock()
    save_raw_content(db, source="news", source_id="1", content="x", url=url)
    assert db.execute.call_args.args[0].compile().params["url"] == stored
