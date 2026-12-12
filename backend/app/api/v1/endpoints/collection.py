"""News collection: the feeds that are read, recent runs, and a button to start one."""
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.models.sentiment import CollectionRun, ScrapedSource, SourceType
from app.tasks.sentiment_tasks import collect_news_content_task

router = APIRouter()


class Feed(BaseModel):
    name: str
    new: int
    error: Optional[str] = None


class Run(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ran_at: datetime
    status: str
    new_items: int
    feeds: List[Feed]
    error: Optional[str] = None


@router.get("/runs", response_model=List[Run])
def list_runs(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    """The latest news collection runs, newest first."""
    return db.query(CollectionRun).order_by(CollectionRun.id.desc()).limit(limit).all()


@router.post("/run", status_code=202)
def start_run():
    """Queue a collection now. It appears in /runs when it finishes."""
    return {"task_id": collect_news_content_task.delay().id}


class Source(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: Optional[str]
    identifier: str
    is_active: bool


class Sources(BaseModel):
    feeds: List[Source]
    newsapi_key_set: bool  # only whether it is set: the key itself stays on the server


class SourceSwitch(BaseModel):
    is_active: bool


@router.get("/sources", response_model=Sources)
def list_sources(db: Session = Depends(get_db)):
    """The stored news feeds. The Yahoo feed of each holding is built at run time and not listed."""
    feeds = (
        db.query(ScrapedSource)
        .filter(ScrapedSource.source_type == SourceType.NEWS.value)
        .order_by(ScrapedSource.name)
        .all()
    )
    return {"feeds": feeds, "newsapi_key_set": bool(settings.NEWS_API_KEY)}


@router.patch("/sources/{source_id}", response_model=Source)
def switch_source(source_id: int, body: SourceSwitch, db: Session = Depends(get_db)):
    """Turn a stored news feed on or off. Its address cannot be changed here."""
    source = db.get(ScrapedSource, source_id)
    if not source or source.source_type != SourceType.NEWS.value:
        raise HTTPException(status_code=404, detail=f"News feed {source_id} not found")
    source.is_active = body.is_active
    db.commit()
    db.refresh(source)
    return source
