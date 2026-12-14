"""The Dashboard's News Processing line: stalled only when items wait and nothing is getting processed."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.api.v1.endpoints.health import processing_status
from app.models.sentiment import RawContent


@compiles(BigInteger, "sqlite")
def _bigint_as_integer(type_, compiler, **kw):
    return "INTEGER"  # SQLite only auto-numbers an INTEGER primary key


def ago(hours):
    return datetime.now(timezone.utc) - timedelta(hours=hours)


@pytest.mark.parametrize("rows, status", [
    ([], "healthy"),
    ([(1, None)], "healthy"),  # waiting, but not for long
    ([(5, None)], "stalled"),
    ([(9, None), (9, 5)], "stalled"),  # the last one processed was long ago
    ([(9, None), (9, 1)], "healthy"),  # a backlog that is moving
    ([(9, 5)], "healthy"),  # nothing waiting
])
def test_stalled_only_when_items_wait_and_none_is_processed(rows, status):
    engine = create_engine("sqlite://")
    RawContent.__table__.create(engine)
    db = sessionmaker(bind=engine)()
    for i, (collected, processed) in enumerate(rows):
        db.add(RawContent(source="news", source_id=str(i), content="x", collected_at=ago(collected),
                          processed=processed is not None, processed_at=None if processed is None else ago(processed)))
    db.commit()
    assert processing_status(db) == status
    db.close()
