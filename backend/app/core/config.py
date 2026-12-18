"""Application configuration"""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings"""

    # App
    APP_NAME: str = "Stonk Bro"
    VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"

    # Browser origins allowed to call the API (comma separated)
    CORS_ORIGINS: str = "http://localhost:3000,http://stonks.local"

    # Database
    DATABASE_URL: str

    # Redis
    REDIS_URL: str = "redis://redis:6379"

    # API Keys
    ALPHA_VANTAGE_KEY: Optional[str] = None
    NEWS_API_KEY: Optional[str] = None

    # Reddit API (PRAW)
    REDDIT_CLIENT_ID: Optional[str] = None
    REDDIT_CLIENT_SECRET: Optional[str] = None
    REDDIT_USER_AGENT: str = "stonk-bro:v1.0.0 (by /u/your_username)"

    # Ollama (sentiment analysis)
    OLLAMA_URL: str = "http://ollama.ollama.svc.cluster.local:11434"
    OLLAMA_MODEL: str = "qwen2.5:3b"
    # qwen2.5:3b answers an empty list for company extraction; llama3.2:3b does not
    OLLAMA_EXTRACT_MODEL: str = "llama3.2:3b"

    # Penny stock watch scan (docs/penny-stock-watch-spec-2026-12-18.md). The scan runs on the server, so its
    # limits are settings, not browser preferences. Pods read them at start: restart the worker after a change.
    WATCH_MAX_PRICE: float = 5.0
    WATCH_MIN_VOLUME: int = 100_000  # average daily shares: below this a stock cannot be traded at all
    WATCH_EXCHANGES: str = "TOR,VAN,CNQ,NMS,NYQ,ASE"  # Toronto, TSX Venture, CSE, Nasdaq, NYSE, NYSE American. Add PNK for OTC.

    # Caching
    CACHE_TTL_HISTORICAL: int = 86400  # 24 hours for historical data
    CACHE_TTL_REALTIME: int = 300  # 5 minutes for real-time quotes
    CACHE_TTL_FUNDAMENTAL: int = 604800  # 1 week for fundamental data

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
