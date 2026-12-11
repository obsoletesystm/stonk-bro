# System Architecture: Stock Research Platform

**Date:** 2026-01-21
**Architect:** Will McNaughton
**Version:** 1.0
**Project Type:** web-app
**Project Level:** 2
**Status:** Draft

---

## Document Overview

This document defines the system architecture for Stock Research Platform. It provides the technical blueprint for implementation, addressing all functional and non-functional requirements from the PRD.

**Related Documents:**
- Product Requirements Document: `docs/prd-stock-research-platform-2026-01-21.md`
- Product Brief: `docs/product-brief-stock-research-platform-2026-01-21.md`

---

## Executive Summary

The Stock Research Platform is a self-hosted, single-user web application that automates social media sentiment analysis for stock discovery. Built on a modular monolith architecture using FastAPI, React, and PostgreSQL/TimescaleDB, the platform scrapes Reddit, Twitter/X, and news RSS feeds hourly, analyzes sentiment using FinBERT, and surfaces actionable stock opportunities via a dashboard and Discord notifications.

Key architectural decisions:
- **Modular Monolith** pattern for simplicity and maintainability
- **Docker Compose** deployment on dedicated bare-metal server
- **FinBERT** on GPU for financial sentiment analysis
- **TimescaleDB** for efficient time-series storage
- **Local network only** access (http://stonks.local)

---

## Architectural Drivers

These requirements heavily influence architectural decisions:

| Driver | NFR | Architectural Impact |
|--------|-----|----------------------|
| **Data Volume** | NFR-007: Indefinite retention | TimescaleDB with compression; efficient schema design |
| **Collection Reliability** | NFR-002: <30 min collection | Parallel scrapers; timeout handling; isolated failures |
| **Error Resilience** | NFR-004: Graceful errors | Try/except per scraper; circuit breakers; error logging |
| **Simple Deployment** | NFR-009: Docker Compose | Single docker-compose.yml; no orchestration overhead |
| **Performance** | NFR-001: <5s dashboard | Redis caching; pre-computed aggregates |

**Open Questions Resolved:**
1. **Sentiment ML:** FinBERT (pre-trained financial model, GPU-accelerated)
2. **Scraping Strategy:** PRAW for Reddit + Nitter instances for Twitter
3. **Ticker Database:** yfinance lookup (free, always current)

---

## System Overview

### High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    Docker Compose (stonks.local)                │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────┐    ┌──────────────┐    ┌──────────────┐          │
│  │  Nginx   │    │   Frontend   │    │   Backend    │          │
│  │  :80     │───▶│   (React)    │    │  (FastAPI)   │          │
│  └────┬─────┘    └──────────────┘    └──────┬───────┘          │
│       │                                      │                   │
│       │ /api/*                               │                   │
│       └──────────────────────────────────────┘                   │
│                                              │                   │
│                                              ▼                   │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐      │
│  │    Redis     │◀──▶│  PostgreSQL  │◀───│    Worker    │      │
│  │   (Cache)    │    │ (TimescaleDB)│    │   (Celery)   │      │
│  └──────────────┘    └──────────────┘    └──────┬───────┘      │
│                                                  │               │
└──────────────────────────────────────────────────┼───────────────┘
                                                   │
                                                   ▼
                    ┌─────────────────────────────────────┐
                    │          External Sources           │
                    │  Reddit │ Twitter │ News │ yfinance │
                    └─────────────────────────────────────┘
                                                   │
                                                   ▼
                              ┌──────────────────────────┐
                              │    Discord Webhook       │
                              └──────────────────────────┘
```

### Architectural Pattern

**Pattern:** Modular Monolith

**Rationale:**
- Single-user platform doesn't need microservices complexity
- Clear module boundaries within single deployable
- Simpler debugging, deployment, and maintenance
- Can extract to services later if needed (unlikely for personal use)

**Components:**
1. **Nginx** - Reverse proxy, serves frontend, routes API
2. **Frontend (React)** - Dashboard UI
3. **Backend (FastAPI)** - REST API, business logic
4. **Worker (Celery)** - Background scraping, analysis
5. **PostgreSQL + TimescaleDB** - Persistent storage
6. **Redis** - Caching, Celery broker

---

## Technology Stack

### Frontend

| Technology | Version | Purpose |
|------------|---------|---------|
| React | 18+ | UI framework |
| TypeScript | 5+ | Type safety |
| Tailwind CSS | 3+ | Styling |
| Lightweight Charts | 4+ | Financial charts |
| Vite | 5+ | Build tool |

**Rationale:** Modern, well-supported stack you're familiar with. Lightweight Charts specifically designed for financial visualization.

### Backend

| Technology | Version | Purpose |
|------------|---------|---------|
| Python | 3.11+ | Primary language |
| FastAPI | 0.100+ | REST API framework |
| Celery | 5+ | Background tasks |
| SQLAlchemy | 2+ | ORM |
| Alembic | 1.12+ | Migrations |
| Pydantic | 2+ | Validation |

**Rationale:** FastAPI provides async performance, auto-docs, excellent Python ecosystem for ML integration.

### Database

| Technology | Version | Purpose |
|------------|---------|---------|
| PostgreSQL | 15 | Relational database |
| TimescaleDB | 2.12+ | Time-series extension |
| Redis | 7 | Cache, message broker |

**Rationale:** TimescaleDB optimizes time-series queries (sentiment over time), compression for historical data, continuous aggregates for dashboards.

### ML/NLP

| Technology | Purpose |
|------------|---------|
| FinBERT | Financial sentiment analysis |
| transformers (HuggingFace) | Model loading |
| PyTorch | ML runtime |
| NVIDIA CUDA | GPU acceleration |

**Rationale:** FinBERT is pre-trained on financial text, no custom training needed, runs efficiently on NVIDIA M2000.

### Data Collection

| Technology | Purpose |
|------------|---------|
| PRAW | Reddit API client |
| Nitter | Twitter scraping (no API needed) |
| feedparser | RSS parsing |
| yfinance | Stock prices, ticker lookup |

**Rationale:** PRAW is official Reddit library. Nitter avoids expensive Twitter API. yfinance is free and unlimited.

### Infrastructure

| Technology | Purpose |
|------------|---------|
| Docker | Containerization |
| Docker Compose | Orchestration |
| Nginx | Reverse proxy |
| Host cron | Scheduling |

**Rationale:** Docker Compose is right tool for single-machine deployment. Simpler than k8s with no overhead.

---

## System Components

### Component 1: Data Collectors

**Purpose:** Scrape content from external sources

**Responsibilities:**
- Reddit scraping via PRAW (WSB, stocks, investing, pennystocks)
- Twitter scraping via Nitter instances
- News aggregation via RSS feeds
- Stock price fetching via yfinance
- Error handling and rate limit management
- Data normalization across sources

**Interfaces:**
- Input: Celery task trigger (hourly cron)
- Output: raw_content table in PostgreSQL

**FRs Addressed:** FR-001, FR-002, FR-003, FR-004, FR-005

---

### Component 2: Stock Identifier

**Purpose:** Extract and normalize stock mentions from content

**Responsibilities:**
- Parse cashtags ($AAPL format)
- Map company names to tickers (Apple → AAPL)
- Handle variations and common misspellings
- Validate tickers against yfinance
- Tag content with identified stocks

**Interfaces:**
- Input: Raw content records
- Output: Stock-tagged content

**FRs Addressed:** FR-006

---

### Component 3: Sentiment Analyzer

**Purpose:** Calculate sentiment scores using FinBERT

**Responsibilities:**
- Batch process content through FinBERT
- Aggregate sentiment per stock per source
- Generate plain-language summaries
- Filter low-quality sources (bots, low-karma)
- Extract representative quotes

**Interfaces:**
- Input: Stock-tagged content
- Output: sentiment_scores table

**FRs Addressed:** FR-014, FR-015, FR-016, FR-017, FR-018

---

### Component 4: Discovery Engine

**Purpose:** Detect stocks with unusual activity

**Responsibilities:**
- Calculate rolling mention volume baselines
- Detect volume spikes (>2x baseline)
- Detect sentiment shifts (significant positive change)
- Generate discovery alerts (requires both signals)
- Prevent duplicate alerts

**Interfaces:**
- Input: Sentiment scores, historical data
- Output: discoveries table

**FRs Addressed:** FR-007, FR-008, FR-009, FR-010

---

### Component 5: Legitimacy Scorer

**Purpose:** Assess quality and reliability of signals

**Responsibilities:**
- Check cross-source consistency (Reddit vs Twitter vs News)
- Track historical accuracy of similar patterns
- Calculate legitimacy score (1-10)
- Generate explanation of factors

**Interfaces:**
- Input: Sentiment data per source, historical accuracy
- Output: Legitimacy score attached to discoveries

**FRs Addressed:** FR-019, FR-020, FR-021

---

### Component 6: Watchlist Service

**Purpose:** Manage user's tracked stocks

**Responsibilities:**
- Auto-add discovered stocks
- Auto-remove after inactivity (30 days)
- Handle manual add/remove
- Track watchlist changes for notifications

**Interfaces:**
- Input: Discoveries, user API requests
- Output: watchlist table

**FRs Addressed:** FR-011, FR-012, FR-013

---

### Component 7: Notification Service

**Purpose:** Send alerts via Discord

**Responsibilities:**
- Format minimal alert messages
- Send via Discord webhook
- Apply configured thresholds
- Handle delivery failures with retry

**Interfaces:**
- Input: Discoveries, watchlist changes
- Output: Discord messages

**FRs Addressed:** FR-027, FR-028, FR-029, FR-030

---

### Component 8: API Gateway

**Purpose:** Serve data to frontend

**Responsibilities:**
- Dashboard summary endpoint
- Stock detail and history endpoints
- Watchlist CRUD
- Configuration management
- Health checks

**Interfaces:**
- Input: HTTP requests from frontend
- Output: JSON responses

**FRs Addressed:** FR-022, FR-023, FR-024, FR-025, FR-026

---

## Data Architecture

### Data Model

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   stocks    │     │ raw_content │     │  watchlist  │
├─────────────┤     ├─────────────┤     ├─────────────┤
│ id (PK)     │◀───┐│ id (PK)     │     │ id (PK)     │
│ symbol      │    ││ source      │     │ stock_id(FK)│──┐
│ company_name│    ││ content     │     │ added_at    │  │
│ sector      │    ││ author      │     │ source      │  │
└─────────────┘    ││ collected_at│     │ is_active   │  │
       ▲           │└─────────────┘     └─────────────┘  │
       │           │                                      │
       │           │                                      │
       │     ┌─────┴───────────┐    ┌─────────────┐      │
       │     │sentiment_scores │    │ discoveries │      │
       │     │  (hypertable)   │    ├─────────────┤      │
       │     ├─────────────────┤    │ id (PK)     │      │
       └─────│ stock_id (FK)   │    │ stock_id(FK)│◀─────┘
             │ time            │    │ discovered_at│
             │ source          │    │ sentiment   │
             │ score           │    │ legitimacy  │
             │ summary         │    │ summary     │
             └─────────────────┘    └─────────────┘

             ┌─────────────────┐    ┌─────────────┐
             │ mention_volumes │    │ stock_prices│
             │  (hypertable)   │    │ (hypertable)│
             ├─────────────────┤    ├─────────────┤
             │ stock_id (FK)   │    │ stock_id(FK)│
             │ time            │    │ time        │
             │ source          │    │ open/high/  │
             │ count           │    │ low/close   │
             │ baseline        │    │ volume      │
             └─────────────────┘    └─────────────┘
```

### Database Schema

```sql
-- Core reference table
CREATE TABLE stocks (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(10) UNIQUE NOT NULL,
    company_name VARCHAR(255),
    sector VARCHAR(100),
    last_updated TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_stocks_symbol ON stocks(symbol);

-- Raw scraped content (staging)
CREATE TABLE raw_content (
    id BIGSERIAL PRIMARY KEY,
    source VARCHAR(20) NOT NULL,
    source_id VARCHAR(255),
    content TEXT NOT NULL,
    author VARCHAR(255),
    author_karma INTEGER,
    engagement INTEGER,
    url TEXT,
    collected_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ,
    processed BOOLEAN DEFAULT FALSE
);
CREATE INDEX idx_raw_content_collected ON raw_content(collected_at DESC);
CREATE INDEX idx_raw_content_unprocessed ON raw_content(processed) WHERE NOT processed;

-- User watchlist
CREATE TABLE watchlist (
    id SERIAL PRIMARY KEY,
    stock_id INTEGER REFERENCES stocks(id) ON DELETE CASCADE,
    added_at TIMESTAMPTZ DEFAULT NOW(),
    source VARCHAR(50) DEFAULT 'manual',
    is_active BOOLEAN DEFAULT TRUE,
    last_activity TIMESTAMPTZ,
    UNIQUE(stock_id)
);

-- Discovery alerts
CREATE TABLE discoveries (
    id SERIAL PRIMARY KEY,
    stock_id INTEGER REFERENCES stocks(id) ON DELETE CASCADE,
    discovered_at TIMESTAMPTZ DEFAULT NOW(),
    volume_spike_magnitude FLOAT,
    sentiment_shift_magnitude FLOAT,
    sentiment_score FLOAT,
    legitimacy_score FLOAT,
    summary TEXT,
    notified BOOLEAN DEFAULT FALSE
);
CREATE INDEX idx_discoveries_time ON discoveries(discovered_at DESC);

-- TimescaleDB Hypertables

-- Sentiment scores (time-series)
CREATE TABLE sentiment_scores (
    time TIMESTAMPTZ NOT NULL,
    stock_id INTEGER NOT NULL REFERENCES stocks(id),
    source VARCHAR(20) NOT NULL,
    score FLOAT,
    sample_size INTEGER,
    summary TEXT
);
SELECT create_hypertable('sentiment_scores', 'time');
CREATE INDEX idx_sentiment_stock_time ON sentiment_scores(stock_id, time DESC);

-- Mention volumes (time-series)
CREATE TABLE mention_volumes (
    time TIMESTAMPTZ NOT NULL,
    stock_id INTEGER NOT NULL REFERENCES stocks(id),
    source VARCHAR(20) NOT NULL,
    count INTEGER,
    baseline FLOAT
);
SELECT create_hypertable('mention_volumes', 'time');
CREATE INDEX idx_mentions_stock_time ON mention_volumes(stock_id, time DESC);

-- Stock prices (time-series, cached from yfinance)
CREATE TABLE stock_prices (
    time TIMESTAMPTZ NOT NULL,
    stock_id INTEGER NOT NULL REFERENCES stocks(id),
    open NUMERIC(12, 4),
    high NUMERIC(12, 4),
    low NUMERIC(12, 4),
    close NUMERIC(12, 4),
    volume BIGINT
);
SELECT create_hypertable('stock_prices', 'time');
CREATE INDEX idx_prices_stock_time ON stock_prices(stock_id, time DESC);

-- Enable compression on older data (after 7 days)
SELECT add_compression_policy('sentiment_scores', INTERVAL '7 days');
SELECT add_compression_policy('mention_volumes', INTERVAL '7 days');
SELECT add_compression_policy('stock_prices', INTERVAL '7 days');

-- Continuous aggregates for dashboard performance
CREATE MATERIALIZED VIEW sentiment_daily
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 day', time) AS day,
    stock_id,
    source,
    AVG(score) AS avg_score,
    SUM(sample_size) AS total_samples
FROM sentiment_scores
GROUP BY day, stock_id, source;
```

### Data Flow

```
1. COLLECTION (Hourly via cron)
   ┌──────────┐   ┌──────────┐   ┌──────────┐
   │  Reddit  │   │ Twitter  │   │   News   │
   │  (PRAW)  │   │ (Nitter) │   │  (RSS)   │
   └────┬─────┘   └────┬─────┘   └────┬─────┘
        │              │              │
        └──────────────┼──────────────┘
                       ▼
                ┌─────────────┐
                │ raw_content │
                └──────┬──────┘
                       │
2. PROCESSING          ▼
                ┌─────────────┐
                │   Stock     │
                │ Identifier  │
                └──────┬──────┘
                       │
                       ▼
                ┌─────────────┐
                │  FinBERT    │ ◀── GPU (M2000)
                │  Sentiment  │
                └──────┬──────┘
                       │
                       ▼
           ┌───────────┴───────────┐
           ▼                       ▼
    ┌─────────────┐         ┌─────────────┐
    │  sentiment  │         │   mention   │
    │   scores    │         │   volumes   │
    └──────┬──────┘         └──────┬──────┘
           │                       │
3. DETECTION└───────────┬──────────┘
                        ▼
                ┌─────────────┐
                │  Discovery  │
                │   Engine    │
                └──────┬──────┘
                       │
                       ▼
           ┌───────────┴───────────┐
           ▼                       ▼
    ┌─────────────┐         ┌─────────────┐
    │ discoveries │         │  watchlist  │
    └──────┬──────┘         └─────────────┘
           │
4. NOTIFY  ▼
    ┌─────────────┐
    │   Discord   │
    │   Webhook   │
    └─────────────┘
```

---

## API Design

### API Architecture

| Aspect | Decision |
|--------|----------|
| **Style** | REST (JSON) |
| **Base URL** | `http://stonks.local/api/v1/` |
| **Versioning** | URL prefix (`/api/v1/`) |
| **Authentication** | None (local network only) |
| **Documentation** | Auto-generated OpenAPI at `/docs` |

### Endpoints

#### Dashboard

```
GET /api/v1/dashboard
    Response: {
      discoveries: [...],      // Recent discoveries
      watchlist: [...],        // Active watchlist with sentiment
      stats: {                 // System stats
        last_collection: "...",
        total_stocks_tracked: 42,
        discoveries_today: 3
      }
    }

GET /api/v1/discoveries?limit=20&offset=0&days=7
    Response: { items: [...], total: 100, hasMore: true }

GET /api/v1/discoveries/{id}
    Response: { ...discovery detail with quotes }
```

#### Stocks

```
GET /api/v1/stocks/{symbol}
    Response: {
      symbol: "AAPL",
      company_name: "Apple Inc",
      current_sentiment: 7.2,
      legitimacy_score: 8.1,
      volume_24h: 523,
      ...
    }

GET /api/v1/stocks/{symbol}/sentiment?range=30d
    Response: { data: [{ time, score, source }...] }

GET /api/v1/stocks/{symbol}/volume?range=30d
    Response: { data: [{ time, count, source }...] }

GET /api/v1/stocks/{symbol}/price?range=30d
    Response: { data: [{ time, open, high, low, close, volume }...] }

GET /api/v1/stocks/{symbol}/quotes
    Response: { quotes: [{ text, source, author, url, sentiment }...] }
```

#### Watchlist

```
GET /api/v1/watchlist
    Response: { items: [{ symbol, sentiment, legitimacy, added_at }...] }

POST /api/v1/watchlist
    Body: { "symbol": "AAPL" }
    Response: { success: true, item: {...} }

DELETE /api/v1/watchlist/{symbol}
    Response: { success: true }
```

#### Configuration

```
GET /api/v1/config/alerts
PUT /api/v1/config/alerts
    Body: {
      discord_webhook: "https://...",
      notify_discoveries: true,
      notify_watchlist: true,
      min_sentiment_score: 7.0,
      min_legitimacy_score: 6.0
    }

GET /api/v1/config/sources
PUT /api/v1/config/sources
    Body: {
      subreddits: ["wallstreetbets", "stocks"],
      twitter_accounts: ["..."],
      rss_feeds: ["..."]
    }
```

#### System

```
GET /api/v1/health
    Response: {
      status: "healthy",
      db: "connected",
      redis: "connected",
      last_collection: "2026-01-21T14:00:00Z"
    }
```

---

## Non-Functional Requirements Coverage

### NFR-001: Dashboard Load Time (<5s)

**Solution:**
- Redis caching with 5-min TTL for dashboard summary
- TimescaleDB continuous aggregates for pre-computed daily rollups
- Pagination for large lists (limit=20)
- Lazy-load charts on scroll

**Validation:** Browser dev tools, p95 < 5s

---

### NFR-002: Data Collection Duration (<30 min)

**Solution:**
- Parallel Celery tasks for each source (Reddit, Twitter, News)
- 10-minute timeout per scraper
- Fail-fast on blocked sources (don't retry indefinitely)
- Alert if collection exceeds 25 minutes

**Validation:** Task duration logging

---

### NFR-003: Best-Effort Availability

**Solution:**
- Docker `restart: unless-stopped` policy
- Health checks trigger container restarts
- Systemd service for boot startup
- Manual intervention acceptable

**Validation:** Container restart testing

---

### NFR-004: Graceful Error Handling

**Solution:**
- Try/except around each scraper
- Isolated Celery tasks (one failure doesn't block others)
- Structured error logging with context
- Circuit breaker pattern for external APIs

**Validation:** Simulate source failures

---

### NFR-005: Local Network Access

**Solution:**
- Nginx bound to LAN IP only
- No port forwarding configured
- Access via http://stonks.local
- Firewall allows only local network

**Validation:** External IP scan

---

### NFR-006: No Authentication Required

**Solution:**
- No auth middleware
- All endpoints public (trusted network)
- No session management

**Validation:** Direct access without login

---

### NFR-007: Indefinite Data Retention

**Solution:**
- TimescaleDB compression after 7 days
- No auto-delete policies
- Disk space monitoring with 80% alert
- Estimated growth: ~1GB/month

**Validation:** Query historical data

---

### NFR-008: TimescaleDB Storage

**Solution:**
- Hypertables for sentiment_scores, mention_volumes, stock_prices
- Continuous aggregates for dashboard queries
- Compression policies for storage efficiency
- Appropriate indexes for time-range queries

**Validation:** Query performance testing

---

### NFR-009: Docker Compose Deployment

**Solution:**
- Single docker-compose.yml
- All 6 services defined
- `.env` for configuration
- `docker-compose up -d` starts everything

**Validation:** Fresh deployment test

---

### NFR-010: Persistent Volumes

**Solution:**
- Named volumes: postgres_data, redis_data, ml_models
- Volumes survive container restarts
- Backup strategy for postgres_data

**Validation:** Restart and verify data persists

---

### NFR-011: Accessible Logs

**Solution:**
- Structured JSON logging
- `docker-compose logs -f [service]` access
- LOG_LEVEL configurable via env
- Error logs include stack traces

**Validation:** View logs during operation

---

### NFR-012: Modern Browser Support

**Solution:**
- React with ES6+ (transpiled by Vite)
- Standard CSS (Tailwind)
- No bleeding-edge features
- Tested on Chrome, Firefox, Safari

**Validation:** Manual browser testing

---

## Security Architecture

### Security Model

**Approach:** Network-based isolation (not application-level auth)

```
┌─────────────────────────────────────────────────────────┐
│                    PUBLIC INTERNET                       │
│                         ✕ BLOCKED                        │
└─────────────────────────────────────────────────────────┘
                           │
                    ┌──────┴──────┐
                    │   FIREWALL  │
                    └──────┬──────┘
                           │
┌─────────────────────────────────────────────────────────┐
│                    LOCAL NETWORK                         │
│                                                          │
│  ┌──────────┐        ┌──────────────────────────────┐   │
│  │  Your    │  HTTP  │     Stock Research Platform  │   │
│  │ Devices  │◄──────►│     http://stonks.local      │   │
│  └──────────┘        └──────────────────────────────┘   │
│                                                          │
│  DNS: stonks.local → server LAN IP                      │
└─────────────────────────────────────────────────────────┘
```

### Secret Management

| Secret | Storage |
|--------|---------|
| Discord Webhook URL | `.env` file (gitignored) |
| Reddit API credentials | `.env` file |
| PostgreSQL password | `.env` file |

### Application Security

| Practice | Implementation |
|----------|----------------|
| Input validation | Pydantic models |
| SQL injection prevention | SQLAlchemy ORM |
| XSS prevention | React auto-escaping |
| Dependency scanning | pip-audit, npm audit |

---

## Scalability & Performance

### Resource Allocation (32GB RAM Server)

| Service | Memory | CPU |
|---------|--------|-----|
| PostgreSQL | 8GB | 2 cores |
| Redis | 2GB | 0.5 core |
| FastAPI | 2GB | 1 core |
| Celery Worker | 4GB | 2 cores |
| FinBERT (GPU) | 4GB | 1 core |
| Frontend/Nginx | 768MB | 0.75 core |
| System buffer | ~11GB | - |

### Caching Strategy

| Data | Location | TTL |
|------|----------|-----|
| Dashboard summary | Redis | 5 min |
| Stock sentiment | Redis | 5 min |
| Stock prices | Redis | 1 hour |
| Watchlist | Redis | 1 min |
| Static assets | Nginx | 1 day |

### Query Optimization

- TimescaleDB continuous aggregates for hourly/daily rollups
- Composite indexes on (stock_id, time DESC)
- Pagination with sensible limits
- Pre-computed dashboard summary

### FinBERT Performance

- Batch processing (32 items per batch)
- GPU inference on NVIDIA M2000
- Model loaded once at worker startup
- CPU fallback if GPU unavailable

---

## Reliability & Availability

### Auto-Recovery

| Component | Recovery |
|-----------|----------|
| Container crash | `restart: unless-stopped` |
| Server reboot | Systemd starts docker-compose |
| Scraper blocked | Log error, continue with others |
| DB connection lost | Retry with backoff |

### Backup Strategy

| Data | Frequency | Retention | Method |
|------|-----------|-----------|--------|
| PostgreSQL | Daily 2am | 30 days | pg_dump to backup volume |
| Config | On change | Git history | Committed (secrets excluded) |

### Monitoring

| Metric | Method | Alert |
|--------|--------|-------|
| Services up | Docker health checks | Discord if down |
| Disk space | Cron check | Alert at 80% |
| Collection success | Log parsing | 3 consecutive failures |

---

## Development & Deployment

### Project Structure

```
stonk-bro/
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   │   ├── collectors/
│   │   │   └── analysis/
│   │   └── tasks/
│   ├── ml/
│   ├── tests/
│   ├── alembic/
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   ├── Dockerfile
│   └── package.json
├── nginx/
│   └── nginx.conf
├── docker-compose.yml
├── docker-compose.dev.yml
├── .env.example
└── CLAUDE.md
```

### Testing Strategy

| Level | Target | Tools |
|-------|--------|-------|
| Unit | 70%+ coverage | pytest |
| Integration | API endpoints | pytest + test DB |
| E2E | Critical flows | Playwright (optional) |

### Deployment

```bash
# Production deployment
git pull
docker-compose build
docker-compose up -d
docker-compose exec api alembic upgrade head
```

### Host Cron Jobs

```cron
# Hourly collection
0 * * * * docker exec stonk-worker celery -A app.tasks call app.tasks.collect_all

# Daily backup
0 2 * * * docker exec stonk-postgres pg_dump -U stockuser stockdb | gzip > /backups/db-$(date +\%Y\%m\%d).sql.gz

# Weekly cleanup
0 3 * * 0 find /backups -name "db-*.sql.gz" -mtime +30 -delete
```

---

## Requirements Traceability

### Functional Requirements Coverage

| FR | Component | Notes |
|----|-----------|-------|
| FR-001 | Data Collectors (Reddit) | PRAW client |
| FR-002 | Data Collectors (Twitter) | Nitter scraping |
| FR-003 | Data Collectors (News) | feedparser RSS |
| FR-004 | Celery + Cron | Hourly schedule |
| FR-005 | PostgreSQL | raw_content table |
| FR-006 | Stock Identifier | yfinance lookup |
| FR-007 | Discovery Engine | Baseline calculation |
| FR-008 | Discovery Engine | Spike detection |
| FR-009 | Discovery Engine | Sentiment shift |
| FR-010 | Discovery Engine | Alert generation |
| FR-011 | Watchlist Service | Auto-add |
| FR-012 | Watchlist Service | Auto-remove |
| FR-013 | Watchlist Service | Manual CRUD |
| FR-014 | Sentiment Analyzer | FinBERT scoring |
| FR-015 | Sentiment Analyzer | Summary generation |
| FR-016 | Sentiment Analyzer | Quote extraction |
| FR-017 | Data Storage | URL preservation |
| FR-018 | Sentiment Analyzer | Quality filtering |
| FR-019 | Legitimacy Scorer | Cross-source check |
| FR-020 | Legitimacy Scorer | Accuracy tracking |
| FR-021 | Legitimacy Scorer | Score display |
| FR-022 | API + Frontend | Combined view |
| FR-023 | API + Frontend | Trend charts |
| FR-024 | API + Frontend | Volume heatmap |
| FR-025 | API + Frontend | Price overlay |
| FR-026 | API + Frontend | Detail page |
| FR-027 | Notification Service | Discord webhook |
| FR-028 | Notification Service | Trigger config |
| FR-029 | Notification Service | Threshold config |
| FR-030 | Notification Service | Minimal format |

### NFR Coverage

All 12 NFRs addressed in dedicated section above.

---

## Trade-offs & Decisions

### Decision 1: Modular Monolith vs Microservices

**Choice:** Modular Monolith

**Trade-offs:**
- ✓ Simpler deployment and debugging
- ✓ No inter-service communication overhead
- ✓ Single database, no distributed transactions
- ✗ Can't scale components independently
- ✗ Single point of failure

**Rationale:** Single-user, single-machine deployment. Microservices complexity not justified.

---

### Decision 2: FinBERT vs Custom Training

**Choice:** Pre-trained FinBERT

**Trade-offs:**
- ✓ No training data needed
- ✓ Proven accuracy on financial text
- ✓ Immediate deployment
- ✗ Can't customize for specific terminology
- ✗ May not capture Reddit/Twitter slang

**Rationale:** Start with FinBERT, can fine-tune later if data shows opportunity.

---

### Decision 3: PRAW + Nitter vs Full Web Scraping

**Choice:** PRAW for Reddit, Nitter for Twitter

**Trade-offs:**
- ✓ PRAW is stable, official library
- ✓ Nitter avoids expensive Twitter API
- ✗ Nitter instances can go down
- ✗ Rate limits on both

**Rationale:** Most reliable free approach. Can add fallbacks if needed.

---

### Decision 4: Host Cron vs Celery Beat

**Choice:** Host Cron

**Trade-offs:**
- ✓ Simpler, more reliable
- ✓ Survives container restarts
- ✓ Easy to debug and modify
- ✗ Less flexible scheduling
- ✗ Requires host access

**Rationale:** Per CLAUDE.md recommendation. Hourly schedule is simple.

---

## Open Issues & Risks

| Risk | Likelihood | Mitigation |
|------|------------|------------|
| Reddit/Twitter blocks scraping | High | Multiple Nitter instances, PRAW rate limiting, fallback sources |
| FinBERT misreads Reddit slang | Medium | Monitor accuracy, consider fine-tuning |
| Disk fills with historical data | Low | Compression, monitoring, 500GB capacity |
| GPU driver issues | Low | CPU fallback for FinBERT |

---

## Future Considerations

For v2 and beyond (if platform proves valuable):

1. **Broker Integration** - Questrade API for TFSA
2. **Portfolio Tracking** - Track holdings and performance
3. **Mobile PWA** - Responsive dashboard, push notifications
4. **Additional Sources** - Discord servers, Telegram, StockTwits
5. **Custom ML Training** - Fine-tune on collected data
6. **Automated Trading** - Execute trades based on signals

---

## Approval & Sign-off

**Review Status:**
- [x] Product Owner (Will)
- [x] Architecture complete

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-01-21 | Will McNaughton | Initial architecture |

---

## Next Steps

### Phase 4: Sprint Planning & Implementation

Run `/sprint-planning` to:
- Break epics into detailed user stories
- Estimate story complexity
- Plan sprint iterations
- Begin implementation following this blueprint

**Implementation Order (recommended):**
1. **EPIC-001:** Data Collection Pipeline (foundation)
2. **EPIC-002:** Stock Discovery Engine (core value)
3. **EPIC-004:** Sentiment & Legitimacy (intelligence)
4. **EPIC-005:** Dashboard & Visualization (usability)
5. **EPIC-006:** Discord Notifications (alerts)
6. **EPIC-003:** Watchlist Management (personalization)

---

**This document was created using BMAD Method v6 - Phase 3 (Solutioning)**

*To continue: Run `/workflow-status` to see your progress and next recommended workflow.*
