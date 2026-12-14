"""Health check endpoints"""
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.db import get_db
from app.core.config import settings
from app.models.sentiment import RawContent
from app.celery_app import celery_app
import redis
import requests

router = APIRouter()


@router.get("/")
def health_check():
    """Simple health check"""
    return {"status": "ok"}


def readiness_check(db: Session = Depends(get_db)):
    """Ready only if the database answers: nothing works without it. Redis is not checked,
    because losing it degrades the API but does not stop it; /health/detailed reports it."""
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="database unavailable")
    return {"status": "ready"}


def ollama_status() -> str:
    """Ollama answers and has both models pulled. It does not run a model, which takes too long here."""
    try:
        response = requests.get(f"{settings.OLLAMA_URL.rstrip('/')}/api/tags", timeout=3)
        response.raise_for_status()
        pulled = {m["name"] for m in response.json()["models"]}
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return "unreachable"
    wanted = (settings.OLLAMA_MODEL, settings.OLLAMA_EXTRACT_MODEL)
    return "healthy" if all(w in pulled or f"{w}:latest" in pulled for w in wanted) else "model missing"


# A run is queued every 30 minutes, so this is several missed or failed runs
STALLED_AFTER = timedelta(hours=2)


def processing_status(db: Session) -> str:
    """Stalled if items have waited this long and none was processed in that time.

    Age alone is not enough: the newest are processed first, so old ones wait in a long backlog.
    """
    cutoff = datetime.now(timezone.utc) - STALLED_AFTER
    waiting = db.query(RawContent.id).filter(
        RawContent.processed == False, RawContent.collected_at < cutoff  # noqa: E712
    ).first()
    if not waiting:
        return "healthy"
    recent = db.query(RawContent.id).filter(RawContent.processed_at >= cutoff).first()
    return "healthy" if recent else "stalled"


@router.get("/detailed")
def detailed_health_check(db: Session = Depends(get_db)):
    """Detailed health check including database, Redis, the Celery worker, Ollama and content processing"""
    health_status = {
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "environment": settings.ENVIRONMENT,
        "database": "unknown",
        "redis": "unknown",
        "celery": "unknown",
        "ollama": ollama_status(),
        "processing": "unknown"
    }

    # Check database
    try:
        db.execute(text("SELECT 1"))
        health_status["database"] = "healthy"
        health_status["processing"] = processing_status(db)
    except Exception as e:
        health_status["database"] = f"unhealthy: {str(e)}"

    # Check Redis
    try:
        r = redis.from_url(settings.REDIS_URL)
        r.ping()
        health_status["redis"] = "healthy"
    except Exception as e:
        health_status["redis"] = f"unhealthy: {str(e)}"

    # Check Celery worker
    try:
        # Check if any workers are active
        inspect = celery_app.control.inspect()
        active_workers = inspect.active()
        if active_workers:
            health_status["celery"] = "healthy"
        else:
            health_status["celery"] = "no workers found"
    except Exception as e:
        health_status["celery"] = f"unhealthy: {str(e)}"

    return health_status
