"""Text helpers."""
import html
import re
from urllib.parse import urlparse

_BLOCKS = re.compile(r'<(script|style)\b.*?</\1\s*>', re.IGNORECASE | re.DOTALL)
_TAGS = re.compile(r'<[a-zA-Z/!][^>]*>')  # a tag starts with a letter, "/" or "!": "a < b" is not one


def plain_text(value):
    """Feed text as plain text: tags removed, entities decoded, whitespace collapsed.

    RSS summaries and some NewsAPI descriptions arrive as HTML, and the page shows them as text.
    Returns '' for None or empty.
    """
    if not value:
        return ''
    text = _TAGS.sub(' ', _BLOCKS.sub(' ', value))
    return re.sub(r'\s+', ' ', html.unescape(text)).strip()


def web_url(value):
    """The link if it is an http(s) address, else None.

    Feed links end up in an <a href>, where a "javascript:" link runs code when clicked.
    """
    value = (value or '').strip()
    return value if urlparse(value).scheme.lower() in ('http', 'https') else None
