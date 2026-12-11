"""Application configuration"""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings"""

    # App
    APP_NAME: str = "Stonk Bro"
    VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "info"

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

    # TFSA Settings
    TFSA_BIRTH_YEAR: int = 1990
    TFSA_INITIAL_CONTRIBUTION_ROOM: int = 95000

    # Email/SMTP (for alerts)
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    ALERT_EMAIL: Optional[str] = None

    # Rate Limiting
    API_RATE_LIMIT: int = 100  # requests per minute

    # Caching
    CACHE_TTL_HISTORICAL: int = 86400  # 24 hours for historical data
    CACHE_TTL_REALTIME: int = 300  # 5 minutes for real-time quotes
    CACHE_TTL_FUNDAMENTAL: int = 604800  # 1 week for fundamental data

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
