"""News fetching service from multiple sources"""
import logging
import hashlib
import re
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
import redis
import requests
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy.orm import Session
from sqlalchemy import cast, Text

from app.models.news import NewsArticle, SentimentHistory
from app.models.sentiment import CompanyAlias
from app.services.company_linker import ticker_base
from app.services.sentiment_service import get_sentiment_analyzer
from app.core.config import settings
from app.core.db import dialect_insert
from app.utils.text import plain_text, web_url

logger = logging.getLogger(__name__)

# NewsAPI delivers articles a day or more late, so recent days are recomputed. Ten days also covers
# the volume spike baseline: its 7 days and the alert window after them.
HISTORY_DAYS = 10


NEWSAPI_QUERY_LIMIT = 500  # NewsAPI refuses a longer q


def _or_queries(terms: List[str]) -> List[str]:
    """Join the terms with OR into as few queries as fit NewsAPI's length limit."""
    queries: List[str] = []
    for term in terms:
        if queries and len(queries[-1]) + len(' OR ') + len(term) <= NEWSAPI_QUERY_LIMIT:
            queries[-1] += f' OR {term}'
        else:
            queries.append(term)
    return queries


class NewsFetcher:
    """Fetch news from multiple sources"""

    def __init__(self, db: Session, cache=None):
        """
        Initialize news fetcher

        Args:
            db: Database session
            cache: Redis client for company names (default: the app's Redis, connected on first use)
        """
        self.db = db
        self._cache = cache
        self.sentiment_analyzer = None  # Lazy load

    def _get_sentiment_analyzer(self):
        """Lazy load sentiment analyzer"""
        if self.sentiment_analyzer is None:
            self.sentiment_analyzer = get_sentiment_analyzer()
        return self.sentiment_analyzer

    def _cached_name(self, symbol: str) -> Optional[str]:
        try:
            if self._cache is None:
                self._cache = redis.from_url(settings.REDIS_URL)
            name = self._cache.get(f"company_name:{symbol}")
            return (name.decode() if isinstance(name, bytes) else name) or None
        except Exception as e:
            logger.warning(f"Name cache error: {e}")
            return None

    def _cache_name(self, symbol: str, name: str):
        try:
            self._cache.setex(f"company_name:{symbol}", settings.CACHE_TTL_FUNDAMENTAL, name)
        except Exception as e:
            logger.warning(f"Name cache error: {e}")

    def company_names(self, symbols: List[str]) -> Dict[str, List[str]]:
        """Names news would call each stock: approved aliases, else the name Yahoo gives.

        Articles say "Telus", not "T.TO", so a ticker search finds almost nothing. A symbol
        with no known name maps to [] and is searched by ticker as before.
        """
        names: Dict[str, List[str]] = {}
        for symbol in symbols:
            found = [a for (a,) in self.db.query(CompanyAlias.alias).filter(
                CompanyAlias.symbol == symbol.upper(), CompanyAlias.status == 'approved')]
            if not found:
                name = self._cached_name(symbol.upper())  # Yahoo's .info is slow and a name rarely changes
                if not name:
                    try:
                        import yfinance as yf
                        name = (yf.Ticker(symbol).info or {}).get('longName')
                        # "TELUS Corporation" as an exact phrase matches almost nothing; news says "Telus"
                        name = re.sub(r'[,\s]+(corporation|corp|incorporated|inc|limited|ltd|plc|co)\.?$', '', name or '', flags=re.I)
                        if name:  # a failed lookup is not cached, so the next run tries again
                            self._cache_name(symbol.upper(), name)
                    except Exception as e:
                        logger.warning(f"No company name for {symbol}: {e}")
                found = [name] if name else []
            # ETF coverage says "XEQT", not "iShares Core Equity ETF Portfolio" or "XEQT.TO".
            base = ticker_base(symbol)
            if base and base.lower() not in (n.lower() for n in found):
                found = found + [base]
            names[symbol.upper()] = found
        return names

    def _generate_article_id(self, url: str, published_at: datetime) -> str:
        """Generate unique article ID from URL and timestamp"""
        content = f"{url}_{published_at.isoformat()}"
        return hashlib.md5(content.encode()).hexdigest()

    def fetch_from_newsapi(
        self,
        symbols: Optional[List[str]] = None,
        query: Optional[str] = None,
        days: int = 7,
        language: str = 'en'
    ) -> List[Dict[str, Any]]:
        """
        Fetch news from NewsAPI

        Args:
            symbols: List of stock symbols
            query: Custom search query
            days: Number of days of news to fetch
            language: Language code

        Returns:
            List of news articles
        """
        api_key = getattr(settings, 'NEWS_API_KEY', None)

        if not api_key:
            logger.warning("NEWS_API_KEY not configured, skipping NewsAPI")
            return []

        articles = []
        names = self.company_names(symbols) if symbols and not query else {}

        if query:
            queries = [query]
        elif symbols:
            terms = []
            for symbol, found in names.items():
                terms += [f'"{n}"' for n in found] or [symbol]
            queries = _or_queries(terms)
        else:
            queries = ['stock market']

        from_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
        found_articles = []
        for search_query in queries:
            try:
                response = requests.get('https://newsapi.org/v2/everything', params={
                    'q': search_query,
                    'from': from_date,
                    'language': language,
                    'sortBy': 'publishedAt',
                    'apiKey': api_key,
                    'pageSize': 100
                }, timeout=30)
                response.raise_for_status()

                data = response.json()

                if data['status'] != 'ok':
                    logger.error(f"NewsAPI error: {data.get('message')}")
                    continue
                found_articles += data.get('articles', [])
            except requests.exceptions.RequestException as e:
                logger.error(f"Error fetching from NewsAPI: {e}")
            except Exception as e:
                logger.error(f"Unexpected error in NewsAPI fetch: {e}")

        try:
            # Process articles
            for article in found_articles:
                try:
                    # Parse published date
                    published_at = datetime.fromisoformat(
                        article['publishedAt'].replace('Z', '+00:00')
                    )

                    url = web_url(article['url'])  # it becomes a clickable link: http(s) only
                    if not url:
                        continue

                    # Generate article ID
                    article_id = self._generate_article_id(url, published_at)

                    description = plain_text(article.get('description'))  # some sources send HTML

                    # Determine related symbols (simple keyword matching)
                    related_symbols = []
                    if symbols:
                        title_and_desc = f"{article.get('title', '')} {description}".upper()
                        for symbol in symbols:
                            wanted = [symbol.upper()] + [n.upper() for n in names.get(symbol.upper(), [])]
                            # whole words only: "T.TO" must not match inside "XEQT.TO"
                            if any(re.search(rf'(?<![A-Z0-9.]){re.escape(w)}(?![A-Z0-9])', title_and_desc) for w in wanted):
                                related_symbols.append(symbol.upper())

                    articles.append({
                        'article_id': article_id,
                        'source': 'newsapi',
                        'title': article.get('title', ''),
                        'description': description,
                        'content': plain_text(article.get('content')),
                        'url': url,
                        'image_url': article.get('urlToImage'),
                        'author': article.get('author'),
                        'published_at': published_at,
                        'symbols': related_symbols,
                        'category': article.get('source', {}).get('name')
                    })

                except Exception as e:
                    logger.warning(f"Error processing NewsAPI article: {e}")
                    continue

            logger.info(f"Fetched {len(articles)} articles from NewsAPI")

        except Exception as e:
            logger.error(f"Unexpected error in NewsAPI fetch: {e}")

        return articles

    def _existing_ids(self, ids: List[str]) -> set:
        """Which of these article ids are already saved, in one query."""
        return {i for (i,) in self.db.query(NewsArticle.article_id).filter(NewsArticle.article_id.in_(ids))}

    def save_articles_with_sentiment(
        self,
        articles: List[Dict[str, Any]],
        analyze_sentiment: bool = True
    ) -> int:
        """
        Save articles to database with sentiment analysis

        A repeat inside one batch is one article. An article another run saved a moment ago is
        skipped by ON CONFLICT DO NOTHING, so a duplicate never rolls back the rest of the batch.

        Args:
            articles: List of article dictionaries
            analyze_sentiment: Whether to run sentiment analysis

        Returns:
            Number of articles saved
        """
        unique = {a['article_id']: a for a in articles}
        if not unique:
            return 0
        existing = self._existing_ids(list(unique))

        rows = []
        for article_id, article_data in unique.items():
            if article_id in existing:
                logger.debug(f"Article already exists: {article_id}")
                continue
            try:
                # Analyze sentiment if requested
                if analyze_sentiment:
                    analyzer = self._get_sentiment_analyzer()
                    sentiment = analyzer.analyze_article(
                        title=article_data.get('title', ''),
                        description=article_data.get('description'),
                        content=article_data.get('content')
                    )

                    article_data['sentiment_score'] = sentiment['normalized_score']
                    article_data['sentiment_label'] = sentiment['label']
                    article_data['sentiment_confidence'] = sentiment['confidence']
                    article_data['sentiment_details'] = sentiment.get('components')
                    article_data['analyzed_at'] = datetime.now()
                rows.append(article_data)
            except SoftTimeLimitExceeded:
                raise
            except Exception as e:
                logger.error(f"Error preparing article for saving: {e}")

        if not rows:
            return 0
        columns = set().union(*rows)  # one INSERT needs the same keys in every row
        rows = [{c: r.get(c) for c in columns} for r in rows]

        try:
            result = self.db.execute(
                dialect_insert(self.db)(NewsArticle).values(rows)
                .on_conflict_do_nothing(index_elements=['article_id'])
                .returning(NewsArticle.article_id)
            )
            saved_count = len(result.all())
            self.db.commit()
            logger.info(f"Saved {saved_count} new articles")
        except Exception:
            logger.exception("Error saving articles")
            self.db.rollback()
            saved_count = 0

        return saved_count

    def score_unscored(self, limit: int = 200) -> int:
        """Score saved articles that have no sentiment yet, newest first.

        Each article is one slow Ollama call, so this runs in the worker, never in a request.
        Each article is committed on its own, so a crash keeps the work done so far.
        """
        rows = (self.db.query(NewsArticle)
                .filter(NewsArticle.analyzed_at.is_(None))
                .order_by(NewsArticle.published_at.desc())
                .limit(limit).all())
        scored = 0
        for article in rows:
            try:
                s = self._get_sentiment_analyzer().analyze_article(
                    title=article.title, description=article.description, content=article.content)
                article.sentiment_score = s['normalized_score']
                article.sentiment_label = s['label']
                article.sentiment_confidence = s['confidence']
                article.sentiment_details = s.get('components')
                article.analyzed_at = datetime.now()
                self.db.commit()
                scored += 1
            except SoftTimeLimitExceeded:
                raise  # stop here: what is scored is saved, the rest is picked up next run
            except Exception as e:
                logger.error(f"Error scoring article {article.id}: {e}")
                self.db.rollback()
        return scored

    def update_sentiment_history(
        self,
        symbol: str,
        date: Optional[datetime] = None
    ):
        """
        Update aggregated sentiment history for a symbol

        Args:
            symbol: Stock symbol
            date: Date to aggregate. None recomputes each of the last HISTORY_DAYS days.
        """
        if date is None:
            today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            for days_ago in range(HISTORY_DAYS):
                self.update_sentiment_history(symbol, today - timedelta(days=days_ago))
            return

        try:
            # Get all articles for this symbol and date
            start_of_day = date.replace(hour=0, minute=0, second=0, microsecond=0)
            end_of_day = start_of_day + timedelta(days=1)

            # Use text cast to avoid JSON LIKE operator issues
            articles = self.db.query(NewsArticle).filter(
                cast(NewsArticle.symbols, Text).like(f'%"{symbol}"%'),
                NewsArticle.published_at >= start_of_day,
                NewsArticle.published_at < end_of_day,
                NewsArticle.sentiment_score.isnot(None)
            ).all()

            if not articles:
                logger.debug(f"No articles found for {symbol} on {date.date()}")
                return

            # Calculate aggregated metrics
            scores = [a.sentiment_score for a in articles]
            labels = [a.sentiment_label for a in articles]

            avg_sentiment = sum(scores) / len(scores)
            sentiment_std = (sum((s - avg_sentiment) ** 2 for s in scores) / len(scores)) ** 0.5

            positive_count = labels.count('positive')
            neutral_count = labels.count('neutral')
            negative_count = labels.count('negative')

            # Check if history entry exists
            history = self.db.query(SentimentHistory).filter(
                SentimentHistory.symbol == symbol,
                SentimentHistory.date == date
            ).first()

            if history:
                # Update existing
                history.avg_sentiment = avg_sentiment
                history.sentiment_std = sentiment_std
                history.positive_count = positive_count
                history.neutral_count = neutral_count
                history.negative_count = negative_count
                history.total_articles = len(articles)
                history.weighted_sentiment = avg_sentiment  # Can add weights later
                history.updated_at = datetime.now()
            else:
                # Create new
                history = SentimentHistory(
                    symbol=symbol,
                    date=date,
                    avg_sentiment=avg_sentiment,
                    sentiment_std=sentiment_std,
                    positive_count=positive_count,
                    neutral_count=neutral_count,
                    negative_count=negative_count,
                    total_articles=len(articles),
                    weighted_sentiment=avg_sentiment
                )
                self.db.add(history)

            self.db.commit()
            logger.info(f"Updated sentiment history for {symbol} on {date.date()}")

        except Exception as e:
            logger.error(f"Error updating sentiment history: {e}")
            self.db.rollback()
