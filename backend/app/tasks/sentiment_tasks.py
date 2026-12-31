"""
Sentiment collection and analysis tasks.

These tasks handle:
- Scraping Reddit and news sources
- Scoring raw content with Ollama and detecting stock mentions
"""
from celery import Task
from celery.utils.log import get_task_logger
from typing import Dict, List, Optional
from datetime import datetime, timedelta

from app.celery_app import celery_app
from app.core.config import settings
from app.core.db import SessionLocal
from app.models.sentiment import CollectionRun

logger = get_task_logger(__name__)


class DatabaseTask(Task):
    """
    Base task class that provides database session management.
    Automatically closes session after task completion or failure.
    """
    _db = None

    @property
    def db(self):
        if self._db is None:
            self._db = SessionLocal()
        return self._db

    def after_return(self, *args, **kwargs):
        """Close database session after task completes"""
        if self._db is not None:
            self._db.close()
            self._db = None


def _record_run(db, status: str, feeds: Optional[List[dict]] = None, error: Optional[str] = None) -> None:
    """Save one line of collection history. Never raises: the history must not fail the collection."""
    try:
        db.rollback()  # a failed collection can leave the session unusable
        db.add(CollectionRun(status=status, feeds=feeds or [], new_items=sum(f["new"] for f in feeds or []), error=error))
        db.commit()
    except Exception:
        logger.exception("Could not save the collection run")


@celery_app.task(
    bind=True,
    base=DatabaseTask,
    acks_late=True,  # rerun if worker dies; safe because inserts are idempotent
    name='collect_reddit_content',
    max_retries=3,
    default_retry_delay=60,  # 1 minute
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,  # 10 minutes max
    retry_jitter=True,
)
def collect_reddit_content_task(
    self,
    subreddits: Optional[List[str]] = None,
    limit: int = 100,
    scrape_comments: bool = True,
    comment_limit: int = 50
):
    """
    Collect content from Reddit subreddits using PRAW.

    Args:
        subreddits: List of subreddit names to scrape. If None, uses active sources from DB.
        limit: Maximum number of posts to fetch per subreddit.
        scrape_comments: Whether to scrape comments from posts.
        comment_limit: Maximum number of comments to scrape per post.

    Returns:
        dict: Statistics about collected content
    """
    try:
        logger.info(
            f"Starting Reddit collection. Subreddits: {subreddits}, Limit: {limit}, "
            f"Comments: {'yes' if scrape_comments else 'no'}"
        )

        if not (settings.REDDIT_CLIENT_ID and settings.REDDIT_CLIENT_SECRET):
            logger.warning("Reddit credentials not set; skipping Reddit collection")
            return {"status": "skipped", "reason": "no_credentials"}

        # Import here to avoid circular dependencies
        from app.services.reddit_scraper import get_reddit_scraper

        scraper = get_reddit_scraper()

        # Credentials are set, so a failed login is an error worth retrying
        if not scraper.is_authenticated():
            raise RuntimeError("Reddit login failed; check REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET")

        # Scrape subreddits
        results = scraper.scrape_multiple_subreddits(
            db=self.db,
            subreddit_names=subreddits,
            limit_per_subreddit=limit,
            scrape_comments=scrape_comments,
            comment_limit=comment_limit
        )

        if not results:
            logger.warning("No subreddits scraped")
            return {"status": "skipped", "reason": "no_active_sources"}

        # Aggregate statistics
        total_posts = sum(s.get('posts_scraped', 0) for s in results.values())
        total_comments = sum(s.get('comments_scraped', 0) for s in results.values())
        total_skipped = sum(s.get('posts_skipped', 0) for s in results.values())

        logger.info(
            f"Reddit collection complete. Posts: {total_posts}, Comments: {total_comments}, "
            f"Skipped: {total_skipped}"
        )

        return {
            "status": "success",
            "subreddits_scraped": len(results),
            "posts_collected": total_posts,
            "comments_collected": total_comments,
            "posts_skipped": total_skipped,
            "subreddit_breakdown": results,
            "timestamp": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"Reddit collection failed: {e}", exc_info=True)
        # Retry with exponential backoff
        raise


@celery_app.task(
    bind=True,
    base=DatabaseTask,
    acks_late=True,  # rerun if worker dies; safe because inserts are idempotent
    name='collect_news_content',
    max_retries=3,
    default_retry_delay=60,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
)
def collect_news_content_task(
    self,
    feeds: Optional[List[Dict[str, str]]] = None,
    filter_stocks: bool = True
):
    """
    Collect content from RSS news feeds.

    Args:
        feeds: List of dicts with 'url' and 'name'. If None, uses active sources from DB.
        filter_stocks: Whether to filter for stock-related content

    Returns:
        dict: Statistics about collected content
    """
    try:
        logger.info(f"Starting news RSS collection. Filter stocks: {filter_stocks}")

        # Import here to avoid circular dependencies
        from app.services.news_aggregator import get_news_aggregator

        aggregator = get_news_aggregator()

        # Parse feeds
        results = aggregator.parse_multiple_feeds(
            db=self.db,
            feeds=feeds,
            filter_stocks=filter_stocks
        )

        if not results:
            logger.warning("No feeds parsed")
            _record_run(self.db, "skipped", error="no active sources")
            return {"status": "skipped", "reason": "no_active_sources"}

        # Aggregate statistics
        total_articles = sum(s.get('articles_scraped', 0) for s in results.values())
        total_skipped = sum(s.get('articles_skipped', 0) for s in results.values())
        total_filtered = sum(s.get('articles_filtered', 0) for s in results.values())

        logger.info(
            f"News collection complete. Articles: {total_articles}, "
            f"Skipped: {total_skipped}, Filtered: {total_filtered}"
        )

        _record_run(self.db, "success", [
            {"name": name, "new": s.get('articles_scraped', 0), "error": s.get('error')}
            for name, s in results.items()
        ])

        return {
            "status": "success",
            "feeds_scraped": len(results),
            "articles_collected": total_articles,
            "articles_skipped": total_skipped,
            "articles_filtered": total_filtered,
            "feed_breakdown": results,
            "timestamp": datetime.utcnow().isoformat()
        }

    except Exception as e:
        logger.error(f"News collection failed: {e}", exc_info=True)
        _record_run(self.db, "failed", error=str(e)[:500])
        raise


@celery_app.task(
    bind=True,
    base=DatabaseTask,
    name='process_unprocessed_content',
    max_retries=3,
    default_retry_delay=300,  # 5 minutes
    autoretry_for=(Exception,),
)
def process_unprocessed_content_task(self, batch_size: int = 100):
    """
    Score raw content with Ollama and link it to the stocks it mentions.

    See app.services.content_processor for the rules. Ollama being down raises,
    so Celery retries the task.

    Args:
        batch_size: Number of content items to process in one batch

    Returns:
        dict: Processing statistics
    """
    from app.services import watch, watch_news
    from app.services.content_processor import process_unprocessed
    from app.services.sentiment_service import get_sentiment_analyzer

    scan = watch.load()
    stats = process_unprocessed(
        self.db, get_sentiment_analyzer(), batch_size,
        skip_names=watch_news.combined((scan or {}).get("rows", [])),
    )
    logger.info(f"Processed raw content: {stats}")
    build_trending_digests_task.delay()  # new articles may have changed what is trending
    watch_link_task.delay()  # and which news names a watch list stock
    return {"status": "success", **stats, "timestamp": datetime.utcnow().isoformat()}


@celery_app.task(bind=True, base=DatabaseTask, name='build_trending_digests')
def build_trending_digests_task(self):
    """Write a digest for each trending stock whose articles changed. Ollama being down is not an error."""
    from app.services.trending_digest import build_all

    stats = build_all(self.db)
    logger.info(f"Trending digests: {stats}")
    return {"status": "success", **stats}


@celery_app.task(bind=True, base=DatabaseTask, name='watch_scan')
def watch_scan_task(self):
    """Nightly scan for the penny stock watch list. A failed scan keeps the previous one and is not an error."""
    from app.services import watch, watch_news, watch_scorecard
    from app.services.tfsa import today_in_toronto

    stats = watch.run_scan(self.db)
    logger.info(f"Watch scan: {stats}")
    rows = (watch.load() or {}).get("rows", []) if stats["status"] == "success" else []
    try:  # the scorecard must not fail a scan that is already stored; it picks up next night
        if rows:
            stats["recorded"] = watch_scorecard.record_picks(self.db, rows, today_in_toronto())
        stats["scorecard"] = watch_scorecard.settle(self.db, today_in_toronto())
    except Exception:
        self.db.rollback()
        logger.exception("Watch scorecard failed")
    try:  # news is the same: the list stands without it, and the next link run picks it up
        if rows:
            stats["news"] = watch_news.fetch(self.db, rows)
            stats["linked"] = watch_news.link(self.db, rows)
            stats["news_saved"] = watch_scorecard.record_news(
                self.db, rows, watch_news.articles(self.db), today_in_toronto()
            )
    except Exception:
        self.db.rollback()
        logger.exception("Watch news failed")
    return stats


@celery_app.task(bind=True, base=DatabaseTask, name='watch_link')
def watch_link_task(self):
    """Link the watch list stocks to the news that names them. Runs after each batch of processed content."""
    from app.services import watch, watch_news

    scan = watch.load()
    if not scan:
        return {"status": "skipped", "reason": "no_scan"}
    return {"status": "success", "linked": watch_news.link(self.db, scan["rows"])}
