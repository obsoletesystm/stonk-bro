"""The migrations form one line: a second head would stop the api's init container."""
import re
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def test_there_is_exactly_one_head_and_no_revision_is_used_twice():
    revisions, parents = {}, set()
    for path in VERSIONS.glob("*.py"):
        text = path.read_text()
        rev = re.search(r"^revision\s*=\s*['\"]([^'\"]+)['\"]", text, re.M)
        down = re.search(r"^down_revision\s*=\s*(None|['\"]([^'\"]+)['\"])", text, re.M)
        assert rev and down, f"{path.name} has no revision or down_revision"
        assert rev.group(1) not in revisions, f"revision {rev.group(1)} appears twice"
        revisions[rev.group(1)] = path.name
        if down.group(2):
            parents.add(down.group(2))
    assert parents <= set(revisions), f"a down_revision points at a missing file: {parents - set(revisions)}"
    heads = set(revisions) - parents
    assert len(heads) == 1, f"expected one head, found {sorted(heads)}"
