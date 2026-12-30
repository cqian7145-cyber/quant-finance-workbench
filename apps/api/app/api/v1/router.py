from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    ai_research,
    companies,
    market,
    portfolios,
    quant,
    system_ops,
)
from app.core.config import get_settings

__all__ = ["router", "get_settings"]

router = APIRouter(prefix="/api/v1")

router.include_router(system_ops.router, tags=["System & Data Ops"])
router.include_router(market.router, tags=["Market & Macro"])
router.include_router(companies.router, tags=["Companies & Filings"])
router.include_router(quant.router, tags=["Screener, Factors, Models & Backtests"])
router.include_router(portfolios.router, tags=["Simulated Portfolios"])
router.include_router(ai_research.router, tags=["AI Research & Knowledge"])
