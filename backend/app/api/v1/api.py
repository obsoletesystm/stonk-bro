"""API v1 router aggregation"""
from fastapi import APIRouter
from app.api.v1.endpoints import stocks, portfolio, health, alerts, indicators, ml, news, company_aliases, tfsa, collection, watch, notifications

api_router = APIRouter()

# Include endpoint routers
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(stocks.router, prefix="/stocks", tags=["stocks"])
api_router.include_router(portfolio.router, prefix="/portfolio", tags=["portfolio"])
api_router.include_router(alerts.router, prefix="/alerts", tags=["alerts"])
api_router.include_router(indicators.router, prefix="/indicators", tags=["indicators"])
api_router.include_router(ml.router, prefix="/ml", tags=["ml"])
api_router.include_router(news.router, prefix="/news", tags=["news"])
api_router.include_router(company_aliases.router, prefix="/company-aliases", tags=["company-aliases"])
api_router.include_router(tfsa.router, prefix="/tfsa", tags=["tfsa"])
api_router.include_router(collection.router, prefix="/collection", tags=["collection"])
api_router.include_router(watch.router, prefix="/watch", tags=["watch"])
api_router.include_router(notifications.router, prefix="/notifications", tags=["notifications"])
