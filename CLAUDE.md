# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a personal automated stock research and prediction platform for managing a Canadian TFSA investment portfolio. It combines real-time market data analysis, fundamental research, technical indicators, and machine learning-based predictions to support informed investment decisions.

**Critical Context:** This is a single-user, self-hosted platform designed for personal use on a dedicated bare-metal server. All architectural decisions optimize for simplicity, reliability, and cost-efficiency rather than multi-user scalability.

**Hardware:** Dedicated Intel Xeon E3-1240 v5 server (4C/8T, 32GB RAM, 500GB storage, NVIDIA M2000, Ubuntu 24.04)

## Core Architecture Decisions

### Deployment Strategy

The platform runs on a single-node k3s server (Traefik ingress, `local-path` volumes). Manifests are in `k8s/` and applied with `kubectl apply -k k8s`. Images are built on the server and pushed to the in-cluster registry (`localhost:30500`). See README.md for the exact steps.

- Timed jobs are Kubernetes CronJobs that queue one Celery task each (`k8s/scheduled-jobs.yaml`). There is no Celery beat.
- Ollama runs in its own namespace; pods reach it at `http://ollama.ollama.svc.cluster.local:11434`.
- Keep replica counts at 1. Stateful pods use a Recreate strategy because their volumes are ReadWriteOnce.
- The old Docker Compose stack has been retired.

### Technology Stack

**Backend:**
- Python 3.11+ (primary language)
- FastAPI for REST API
- Celery with Redis for background jobs
- pandas/NumPy for data processing
- scikit-learn, XGBoost, PyTorch for ML
- pytest for testing

**Data Storage:**
- PostgreSQL 15+ with TimescaleDB extension (time-series data)
- Redis (caching, rate limiting, Celery broker)
- Optional: MongoDB only if document storage is truly needed

**Frontend:**
- React 18+ with TypeScript (or simple Flask templates for MVP)
- Material-UI or Tailwind CSS
- Lightweight Charts for candlestick/line charts

**Data Sources (Free Tier Priority):**
- **Primary:** yfinance (unlimited, free)
- **Supplementary:** Alpha Vantage (25 req/day free), Financial Modeling Prep
- **News:** NewsAPI free tier, RSS feeds
- **Fundamentals:** SEC EDGAR and SEDAR (free, official sources)

### Key Design Patterns

**Single-User Optimizations:**
- No complex authentication needed (basic auth + VPN access is sufficient)
- No session management across users
- Simple admin interface without role management
- Can run all services on one machine
- Focus on efficient algorithms over horizontal scaling

**Data Flow:**
- Scheduled jobs (k8s CronJobs queueing Celery tasks) fetch data from APIs
- Raw data validated and stored in TimescaleDB
- Analysis engine calculates indicators and metrics
- Results cached in Redis (critical for API rate limiting)
- Frontend fetches from FastAPI endpoints

**ML Pipeline:**
- Feature engineering from historical data
- Multiple models (ARIMA, Random Forest, LSTM)
- Ensemble predictions with confidence intervals
- Weekly retraining via a CronJob
- Model artifacts stored on the `ml-models` PVC

### Kubernetes Architecture

**Workloads (namespace `stonk-bro`):** `postgres` (TimescaleDB), `redis`, `api` (FastAPI, with an Alembic migrate init container), `worker` (Celery), `frontend` (nginx serving the Vite build).

**Jobs:** CronJobs for collection, alerts, news, sentiment history, content processing, and the nightly database backup.

**Data:** PersistentVolumeClaims for `postgres-data`, `ml-models` and `backups`. Back up before touching any of them.

**Networking:** all Services are ClusterIP. Only the Traefik ingress (`stonks.local`, port 80) is reachable from the LAN.

## Development Commands

### Deploying and Troubleshooting

```bash
kubectl apply -k k8s                                  # needs k8s/secret.yaml (and k8s/auth/basic-auth.users if auth is on)
kubectl -n stonk-bro get pods
kubectl -n stonk-bro logs -f deploy/api               # add -c migrate for the migration init container
kubectl -n stonk-bro rollout undo deploy/api          # roll back a bad rollout
kubectl -n stonk-bro exec deploy/api -- alembic upgrade head
kubectl -n stonk-bro create job --from=cronjob/backup backup-now
```

### Backend Development

```bash
# Install dependencies
pip install -r requirements.txt

# Run development server (with auto-reload)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Run tests
pytest

# Run tests with coverage
pytest --cov=app tests/

# Run linting
ruff check .
black --check .

# Format code
black .
ruff check --fix .

# Run Celery worker locally
celery -A app.celery worker --loglevel=info


# Database migrations
alembic revision --autogenerate -m "description"
alembic upgrade head
alembic downgrade -1
```

### Frontend Development

```bash
# Install dependencies
npm install

# Run development server
npm start

# Build for production
npm run build

# Run tests
npm test

# Run linting
npm run lint
```

### Data Management

```bash
# Fetch initial historical data (one-time setup)
python scripts/fetch_historical_data.py --years 5

# Update daily prices (run via cron or Celery)
python scripts/update_daily_prices.py

# Backfill missing data
python scripts/backfill_data.py --start-date 2020-01-01

# Clean up old data
python scripts/cleanup_old_data.py --days 730
```

### ML Model Training

```bash
# Train all models
python ml/train_models.py --symbols all

# Train specific model
python ml/train_models.py --model lstm --symbols AAPL,GOOGL

# Evaluate model performance
python ml/evaluate_models.py --model-version v1.2

# Generate predictions
python ml/generate_predictions.py --horizon 30
```

## Critical Implementation Details

### TFSA Contribution Room Calculation

The TFSA contribution room calculation is critical and must be accurate:

```python
# Formula: Current Room = Previous Year Room + Annual Limit + Withdrawals - Contributions
# Annual limits by year (update annually):
TFSA_ANNUAL_LIMITS = {
    2009: 5000, 2010: 5000, 2011: 5000, 2012: 5000,
    2013: 5500, 2014: 5500, 2015: 10000, 2016: 5500,
    2017: 5500, 2018: 5500, 2019: 6000, 2020: 6000,
    2021: 6000, 2022: 6000, 2023: 6500, 2024: 7000,
    2025: 7000, 2026: 7000, 2027: 7500  # Update this annually
}

# User must provide:
# - Birth year (to determine when they turned 18)
# - Historical contributions and withdrawals
# - System calculates available room
```

### API Rate Limiting Strategy

Critical for staying within free tier limits:

```python
# Alpha Vantage: 25 requests/day, 5 requests/minute
# Strategy:
# 1. Cache aggressively (Redis with 1-day TTL for historical data)
# 2. Prioritize portfolio/watchlist stocks
# 3. Use yfinance as primary (unlimited)
# 4. Only use Alpha Vantage for data yfinance doesn't have
# 5. Implement exponential backoff on rate limit errors
# 6. Track API usage in database to monitor limits
```

### Stock Data Schema (TimescaleDB)

```sql
-- Hypertable for price data (optimized for time-series queries)
CREATE TABLE stock_quotes (
    symbol VARCHAR(10) NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL,
    open NUMERIC(12, 4),
    high NUMERIC(12, 4),
    low NUMERIC(12, 4),
    close NUMERIC(12, 4),
    volume BIGINT,
    adjusted_close NUMERIC(12, 4),
    PRIMARY KEY (symbol, timestamp)
);

-- Convert to hypertable (TimescaleDB)
SELECT create_hypertable('stock_quotes', 'timestamp');

-- Create indexes for common queries
CREATE INDEX idx_stock_quotes_symbol_time ON stock_quotes (symbol, timestamp DESC);
```

### Prediction Model Architecture

**Ensemble Approach:**
1. **ARIMA:** Short-term (1-7 days), fast, good baseline
2. **Random Forest:** Medium-term (1-3 months), handles non-linearity
3. **LSTM:** Long-term (6-12 months), captures temporal patterns
4. **Ensemble:** Weighted average based on historical accuracy per horizon

**Feature Engineering:**
- Price-based: returns, momentum, gaps
- Technical: MA, MACD, RSI, Bollinger Bands
- Fundamental: P/E, ROE, debt ratios (quarterly updates)
- Sentiment: news sentiment scores
- Market context: sector returns, VIX, correlation

**Model Retraining:**
- Daily incremental updates
- Weekly full retraining for short-term models
- Monthly for long-term models
- Trigger immediate retraining if accuracy drops >5%

## Project Structure

When implementing, follow this structure:

```
stonk-bro/
├── backend/
│   ├── app/
│   │   ├── api/          # FastAPI routes
│   │   │   ├── v1/
│   │   │   │   ├── endpoints/
│   │   │   │   │   ├── portfolio.py
│   │   │   │   │   ├── stocks.py
│   │   │   │   │   ├── screening.py
│   │   │   │   │   └── alerts.py
│   │   │   │   └── api.py
│   │   │   └── deps.py
│   │   ├── core/         # Config, security, dependencies
│   │   │   ├── config.py
│   │   │   ├── security.py
│   │   │   └── db.py
│   │   ├── models/       # SQLAlchemy models
│   │   │   ├── portfolio.py
│   │   │   ├── stock.py
│   │   │   └── alert.py
│   │   ├── schemas/      # Pydantic schemas
│   │   ├── services/     # Business logic
│   │   │   ├── data_fetcher.py
│   │   │   ├── analyzer.py
│   │   │   └── screener.py
│   │   └── tasks/        # Celery tasks
│   │       ├── data_tasks.py
│   │       └── ml_tasks.py
│   ├── ml/
│   │   ├── models/       # ML model definitions
│   │   │   ├── arima.py
│   │   │   ├── random_forest.py
│   │   │   └── lstm.py
│   │   ├── features/     # Feature engineering
│   │   │   ├── technical.py
│   │   │   ├── fundamental.py
│   │   │   └── sentiment.py
│   │   ├── training/     # Training scripts
│   │   │   └── train_models.py
│   │   └── inference/    # Prediction generation
│   │       └── predict.py
│   ├── scripts/          # Data fetching, maintenance scripts
│   │   ├── fetch_historical_data.py
│   │   ├── update_daily_prices.py
│   │   ├── fetch_news.py
│   │   └── cleanup_old_data.py
│   ├── tests/
│   │   ├── unit/
│   │   ├── integration/
│   │   └── conftest.py
│   ├── alembic/          # Database migrations
│   │   ├── versions/
│   │   └── env.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── pyproject.toml    # Optional: for poetry
├── frontend/
│   ├── src/
│   │   ├── components/   # React components
│   │   │   ├── Portfolio/
│   │   │   ├── Charts/
│   │   │   ├── Screener/
│   │   │   └── Common/
│   │   ├── pages/        # Page components
│   │   │   ├── Dashboard.tsx
│   │   │   ├── Portfolio.tsx
│   │   │   ├── StockDetail.tsx
│   │   │   └── Screener.tsx
│   │   ├── services/     # API clients
│   │   │   └── api.ts
│   │   ├── hooks/        # Custom hooks
│   │   ├── utils/        # Utilities
│   │   └── App.tsx
│   ├── public/
│   ├── Dockerfile
│   ├── package.json
│   └── tsconfig.json
├── k8s/                  # kustomize manifests
├── .env.example
├── .gitignore
├── README.md
└── CLAUDE.md
```

## Common Pitfalls to Avoid

1. **Over-Engineering:** This is a single-user app. Don't build multi-tenant features, complex auth systems, or horizontal scaling that isn't needed. Keep replica counts at 1 unless you have a specific reason.

2. **API Costs:** Never assume unlimited API access. Always check free tier limits and cache aggressively.

3. **ML Overfitting:** Use proper train/validation/test splits with time-based splitting (no look-ahead bias). Cross-validate.

4. **TFSA Rules:** Don't guess at contribution limits or qualified investments. Use CRA official data.

5. **Security Theater:** Focus on practical security (HTTPS, VPN access, strong passwords) rather than enterprise-grade solutions that add complexity.

6. **Ignoring Data Quality:** Always validate data from external APIs. Price spikes, missing values, and corporate actions need handling.

7. **Real-time Trading:** This is a research and analysis tool, not a high-frequency trading system. End-of-day data is sufficient for most use cases.

8. **Deployment Pitfalls:**
   - **Image tags:** the node never re-pulls a cached tag (`IfNotPresent`). Bump `newTag` in `k8s/kustomization.yaml` for every new image.
   - **Stray build files:** keep `backend/.dockerignore` current. macOS `._*` files once crashed the migration init container.
   - **Recreate rollouts:** a failing api rollout means downtime. Check the migrate init container logs first.
   - **Persistent data:** back up the `backups` PVC contents off the server. Never delete a PVC with the `Delete` reclaim policy.
   - **Secrets:** `k8s/secret.yaml` and `k8s/auth/basic-auth.users` are git-ignored. Never commit them.

## Performance Optimization

**Database:**
- Use TimescaleDB continuous aggregates for common queries
- Index on (symbol, timestamp DESC) for time-series queries
- Partition old data to cold storage after 2 years

**Caching Strategy:**
- Historical data: 24-hour Redis TTL
- Live quotes: 5-minute TTL during market hours
- Fundamental data: 1-week TTL
- Predictions: Until next model run

**Background Jobs:**
- Data fetching: Run after market close (4:30 PM ET)
- Model training: Run overnight (low resource usage hours)
- News aggregation: Every 6 hours
- Alert checks: Every 5-15 minutes

## Testing Strategy

**Unit Tests:**
- All service functions
- Feature engineering logic
- TFSA calculation accuracy
- API rate limiting

**Integration Tests:**
- API endpoints with test database
- Celery task execution
- Database migrations
- External API mocking

**ML Model Tests:**
- Prediction accuracy within thresholds
- Feature importance sanity checks
- Model serialization/deserialization
- Confidence interval coverage

## Monitoring and Maintenance

**Health Checks:**
- API availability
- Database connectivity
- Redis connectivity
- Celery worker status
- Disk space (time-series data grows)

**Key Metrics to Track:**
- API rate limit usage (stay under limits)
- Model prediction accuracy (MAPE)
- Database query performance
- Cache hit rates
- Background job success/failure rates

**Backup Strategy:**
- Daily PostgreSQL dumps to external drive
- Weekly full system backup
- Test restore procedure quarterly
- Optional: Backblaze B2 for offsite backup ($0-5/month)

## Implementation Roadmap

**Phase 1 - MVP (Months 1-3):**
- Portfolio tracking (manual entry)
- Basic screener (fundamental filters)
- Price charts with technical indicators
- Email alerts
- TFSA contribution tracking
- k3s deployment with CronJobs
- Basic monitoring (docker stats, logs)

**Phase 2 - Analytics (Months 4-6):**
- Advanced technical analysis
- News aggregation and sentiment
- Watchlists
- Performance analytics
- Benchmark comparison

**Phase 3 - ML Predictions (Months 7-9):**
- Price prediction models (ARIMA, Random Forest, LSTM)
- Confidence intervals
- Model accuracy tracking
- Backtesting framework

**Phase 4 - Polish (Months 10-12):**
- Mobile-responsive PWA
- Advanced charting
- Export/reporting
- Optional: Broker integration (Questrade API)

## External Resources

- **Spec Document:** See `stock-research-app-spec.md` for complete requirements
- **yfinance Docs:** https://github.com/ranaroussi/yfinance
- **Alpha Vantage API:** https://www.alphavantage.co/documentation/
- **TimescaleDB Docs:** https://docs.timescale.com/
- **TFSA Rules:** https://www.canada.ca/en/revenue-agency/services/tax/individuals/topics/tax-free-savings-account.html
- **NVIDIA Docker:** https://github.com/NVIDIA/nvidia-docker
- **FastAPI Docs:** https://fastapi.tiangolo.com/

## Notes for Claude Code

- When implementing features, prioritize simplicity and maintainability over premature optimization
- Always consider API rate limits when adding data fetching code
- TFSA contribution calculations must be precise - validate against CRA documentation
- ML predictions should include confidence intervals and uncertainty communication
- Single-user, single-node k3s deployment: keep it simple
- Use PersistentVolumeClaims for all persistent data (never store data in containers)
- Scheduled work is a k8s CronJob that queues a Celery task (no Celery beat)
- Set resource limits on every workload so none can use all 32GB RAM
- GPU is only for ML training, not inference
- Test ML models thoroughly before trusting predictions
- Cache aggressively to minimize API usage and costs
- Use environment variables (ConfigMap/Secret in k8s) for configuration, never hardcode
