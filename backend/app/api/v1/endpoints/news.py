"""News and sentiment endpoints"""
import json

import requests
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from typing import Optional, List
from datetime import datetime

from app.core.config import settings
from app.core.db import get_db
from app.services.news_service import NewsService
from app.services.news_fetcher import NewsFetcher
from app.tasks.news_tasks import score_news_task
from app.services.sentiment_service import get_sentiment_analyzer
from app.services import stock_chat, trending, trending_digest
from app.schemas import news as news_schemas
import logging

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/articles", response_model=news_schemas.NewsListResponse)
def get_news_articles(
    symbols: Optional[str] = Query(None, description="Comma-separated stock symbols"),
    sentiment: Optional[str] = Query(None, pattern="^(positive|neutral|negative)$"),
    from_date: Optional[datetime] = None,
    to_date: Optional[datetime] = None,
    source: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db)
):
    """
    Get news articles with filtering and pagination

    Args:
        symbols: Filter by stock symbols (comma-separated)
        sentiment: Filter by sentiment (positive, neutral, negative)
        from_date: Start date
        to_date: End date
        source: Filter by news source
        page: Page number
        page_size: Items per page
        db: Database session

    Returns:
        Paginated list of news articles
    """
    try:
        # Parse symbols
        symbol_list = None
        if symbols:
            symbol_list = [s.strip().upper() for s in symbols.split(",")]

        # Get articles
        articles, total = NewsService.get_news(
            db,
            symbols=symbol_list,
            sentiment=sentiment,
            from_date=from_date,
            to_date=to_date,
            source=source,
            page=page,
            page_size=page_size
        )

        has_next = (page * page_size) < total

        return {
            'articles': articles,
            'total': total,
            'page': page,
            'page_size': page_size,
            'has_next': has_next
        }

    except Exception as e:
        logger.error(f"Error fetching news: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{symbol}/recent", response_model=List[news_schemas.NewsArticleResponse])
def get_recent_news(
    symbol: str,
    hours: int = Query(24, ge=1, le=168),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db)
):
    """
    Get recent news for a symbol

    Args:
        symbol: Stock symbol
        hours: Hours to look back
        limit: Maximum articles to return
        db: Database session

    Returns:
        List of recent articles
    """
    try:
        articles = NewsService.get_recent_news(
            db,
            symbols=[symbol.upper()],
            hours=hours,
            limit=limit
        )

        return articles

    except Exception as e:
        logger.error(f"Error fetching recent news for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/{symbol}/ask")
def ask_about_news(symbol: str, body: news_schemas.NewsQuestion, db: Session = Depends(get_db)):
    """
    Answer a question about a stock from its news of the last 30 days and its stored price facts
    (recent changes, range, RSI, 50-day average, and the holding if any), streamed as JSON lines:
    {"sources": [...]} first, then {"text": "..."} pieces, then {"done": true} (or {"error": "..."}).
    """
    symbol = symbol.upper()
    articles = NewsService.get_recent_news(
        db, symbols=[symbol], hours=stock_chat.DAYS * 24, limit=stock_chat.MAX_ARTICLES
    )
    facts = stock_chat.facts(db, symbol)
    if not articles and not facts:
        raise HTTPException(status_code=404, detail=f"No news or prices stored for {symbol}")
    system, used = stock_chat.build_prompt(symbol, articles, facts)
    sources = [
        {"title": a.title, "url": a.url, "published_at": a.published_at.isoformat(), "source": a.source}
        for a in used
    ]
    try:
        pieces = stock_chat.ask(system, body.question)
    except requests.RequestException as e:
        logger.warning(f"Ollama did not answer a question about {symbol}: {e}")
        raise HTTPException(status_code=503, detail="The language model is not answering. Try again in a few minutes.")

    def lines():
        yield json.dumps({"sources": sources}) + "\n"
        try:
            for text in pieces:
                yield json.dumps({"text": text}) + "\n"
            yield json.dumps({"done": True}) + "\n"
        except Exception as e:
            logger.warning(f"Answer about {symbol} cut off: {e}")
            yield json.dumps({"error": "The answer was cut off. Try again."}) + "\n"

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@router.get("/{symbol}/sentiment", response_model=news_schemas.SentimentSummaryResponse)
def get_sentiment_summary(
    symbol: str,
    days: int = Query(7, ge=1, le=30),
    db: Session = Depends(get_db)
):
    """
    Get sentiment summary for a symbol

    Args:
        symbol: Stock symbol
        days: Number of days to analyze
        db: Database session

    Returns:
        Sentiment summary with statistics
    """
    try:
        summary = NewsService.get_sentiment_summary(db, symbol, days)

        # Get historical data
        from_date = summary['period_start']
        to_date = summary['period_end']

        history = NewsService.get_sentiment_history(
            db, symbol, from_date, to_date
        )

        summary['history'] = history

        return summary

    except Exception as e:
        logger.error(f"Error getting sentiment summary for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{symbol}/top-news")
def get_top_news(
    symbol: str,
    sentiment_type: str = Query("positive", pattern="^(positive|negative)$"),
    limit: int = Query(10, ge=1, le=50),
    days: int = Query(7, ge=1, le=30),
    db: Session = Depends(get_db)
):
    """
    Get top news articles by sentiment

    Args:
        symbol: Stock symbol
        sentiment_type: Type of sentiment to filter
        limit: Number of articles
        days: Days to look back
        db: Database session

    Returns:
        List of top articles
    """
    try:
        articles = NewsService.get_top_news_by_sentiment(
            db, symbol, sentiment_type, limit, days
        )

        return articles

    except Exception as e:
        logger.error(f"Error getting top news for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/fetch", response_model=news_schemas.NewsFetchResponse)
def fetch_news(
    request: news_schemas.NewsFetchRequest,
    db: Session = Depends(get_db)
):
    """
    Fetch news from external sources

    Args:
        request: News fetch request
        db: Database session

    Returns:
        Fetch result
    """
    if not settings.NEWS_API_KEY:
        raise HTTPException(status_code=503, detail="NEWS_API_KEY is not set, so there is no news source to fetch from")

    try:
        fetcher = NewsFetcher(db)

        articles = fetcher.fetch_from_newsapi(
            symbols=request.symbols, query=request.query, days=request.days
        )

        # Save now, score later: scoring is one slow Ollama call per article, so the worker does it
        saved = fetcher.save_articles_with_sentiment(articles, analyze_sentiment=False)
        if request.analyze_sentiment:
            score_news_task.delay(request.symbols)

        return {
            'articles_fetched': len(articles),
            'articles_saved': saved,
            'sources_used': ['newsapi'],
            'message': f'Saved {saved} articles' + (', scoring sentiment in the background' if request.analyze_sentiment and saved else '')
        }

    except Exception as e:
        logger.error(f"Error fetching news: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/analyze", response_model=news_schemas.SentimentAnalysisResponse)
def analyze_sentiment(request: news_schemas.SentimentAnalysisRequest):
    """
    Analyze sentiment of arbitrary text

    Args:
        request: Text to analyze

    Returns:
        Sentiment analysis result
    """
    try:
        analyzer = get_sentiment_analyzer()
        result = analyzer.analyze_text(request.text)

        return {
            **result,
            'timestamp': datetime.now()
        }

    except Exception as e:
        logger.error(f"Error analyzing sentiment: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/trending", response_model=List[news_schemas.TrendingStock])
def get_trending_stocks(
    window_hours: int = Query(48, ge=6, le=168),
    limit: int = Query(10, ge=1, le=25),
    db: Session = Depends(get_db),
):
    """
    Stocks with at least 3 distinct articles in the window, at least twice their usual rate over the
    14 days before it, and a first tagged article at least a week old. Most talked about first.
    """
    rows = trending.get_trending(db, window_hours=window_hours, limit=limit)
    trending_digest.attach(rows)
    return rows


@router.get("/stats")
def get_news_stats(
    symbol: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Get news statistics

    Args:
        symbol: Optional symbol filter
        db: Database session

    Returns:
        News statistics
    """
    try:
        stats = NewsService.get_news_stats(db, symbol)
        return stats

    except Exception as e:
        logger.error(f"Error getting news stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))
