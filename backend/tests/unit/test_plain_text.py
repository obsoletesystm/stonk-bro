"""Feed HTML becomes plain text before it is stored."""
from types import SimpleNamespace

from app.services.news_aggregator import NewsAggregatorService
from app.utils.text import plain_text

BENZINGA = ('<p class="wp-block-paragraph"><strong>Galaxy Digital Inc.</strong> '
            '<a href="https://x/quote/GLXY?utm_source=a&amp;b=1">(NASDAQ:GLXY)</a> stock slumped &amp; fell.</p>')


def test_tags_are_removed_and_entities_decoded():
    assert plain_text(BENZINGA) == "Galaxy Digital Inc. (NASDAQ:GLXY) stock slumped & fell."


def test_nested_links_and_whitespace_collapse():
    assert plain_text('<p>a</p>\n\n<p>b <a href="u"><a class="t" href="u">(X)</a></a></p>') == "a b (X)"


def test_script_and_style_content_is_dropped():
    assert plain_text("hi<script>var a = 1 < 2;</script><style>p{x:y}</style> there") == "hi there"


def test_plain_text_with_a_less_than_sign_is_left_alone():
    assert plain_text("Shares fell when a < b and c > d, up 5%") == "Shares fell when a < b and c > d, up 5%"


def test_empty_values():
    assert plain_text(None) == "" and plain_text("") == ""


def test_an_rss_summary_is_stored_as_text():
    entry = SimpleNamespace(summary=BENZINGA)
    assert "<" not in NewsAggregatorService()._extract_description(entry)
    entry = SimpleNamespace(content=[{"value": "<b>Hi</b> &amp; bye"}])
    assert NewsAggregatorService()._extract_description(entry) == "Hi & bye"
