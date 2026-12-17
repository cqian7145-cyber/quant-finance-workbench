from __future__ import annotations

from datetime import date
from typing import Any
from pydantic import BaseModel, Field


class ScreenerRuleInput(BaseModel):
    field: str
    operator: str
    value: Any


class ScreenerRunRequest(BaseModel):
    universe_code: str = "US_CORE_50_STATIC"
    logic: str = "AND"
    rules: list[ScreenerRuleInput] = Field(default_factory=list)
    only_with_prices: bool = False
    save_name: str | None = None


class DatasetBuildRequest(BaseModel):
    name: str = "us_core_daily"
    symbols: list[str] | None = None
    adjustment_method: str = "SPLIT_ADJUSTED"
    universe_code: str = "US_CORE_50_STATIC"


class FactorEvaluateRequest(BaseModel):
    dataset_id: str
    horizon_days: int = Field(default=5, ge=1, le=60)
    quantiles: int = Field(default=5, ge=2, le=10)
    start_date: date | None = None
    end_date: date | None = None


class ExperimentCreateRequest(BaseModel):
    dataset_id: str
    name: str = "LightGBM Multi-Factor Experiment"
    model_type: str = "lightgbm"
    engine: str = "auto"
    features: list[str] = Field(
        default_factory=lambda: [
            "momentum_20d",
            "momentum_60d",
            "reversal_5d",
            "volatility_20d",
            "dollar_volume_20d",
        ]
    )
    horizon_days: int = Field(default=5, ge=1, le=60)
    train_start: date
    train_end: date
    valid_start: date
    valid_end: date
    test_start: date
    test_end: date
    purge_days: int = Field(default=5, ge=0, le=60)
    embargo_days: int = Field(default=2, ge=0, le=30)
    random_seed: int = 42
    parameters: dict[str, Any] = Field(default_factory=dict)
    run_async: bool = False
    idempotency_key: str | None = None


class BacktestCreateRequest(BaseModel):
    name: str = "Top-K Weekly Next-Open Backtest"
    dataset_id: str
    strategy_id: str | None = None
    experiment_id: str | None = None
    factor_id: str | None = None
    benchmark_symbol: str = "SPY"
    start_date: date | None = None
    end_date: date | None = None
    initial_cash: float = Field(default=100000.0, gt=0)
    top_k: int = Field(default=3, ge=1, le=50)
    commission_bps: float = Field(default=5.0, ge=0, le=500)
    slippage_bps: float = Field(default=5.0, ge=0, le=500)
    rebalance_frequency: str = "WEEKLY"
    execution_rule: str = "next_open"
    run_async: bool = False
    idempotency_key: str | None = None


class PortfolioCreateRequest(BaseModel):
    name: str
    description: str | None = None
    initial_cash: float = Field(default=100000.0, gt=0)
    base_currency: str = "USD"


class PortfolioTransactionRequest(BaseModel):
    transaction_type: str  # BUY, SELL, DIVIDEND, SPLIT, CASH_ADJUST
    trade_date: date
    symbol: str | None = None
    quantity: float | None = None
    price: float | None = None
    fees: float = Field(default=0.0, ge=0)
    cash_amount: float | None = None
    split_ratio: float | None = None
    note: str | None = None


class ResearchRunRequest(BaseModel):
    question: str = "Evaluate business fundamentals, balance sheet quality, valuation, and key downside risks."
    symbol: str = "MSFT"
    as_of_date: date | None = None
    workflow_engine: str = "research_director"  # research_director | tradingagents
    run_async: bool = False
    idempotency_key: str | None = None


class ReportReviewRequest(BaseModel):
    status: str = "APPROVED"  # DRAFT | APPROVED | ARCHIVED


class ObsidianExportRequest(BaseModel):
    subfolder: str = "10-企业研究/AQUILA-Reports"
    filename: str | None = None
    overwrite: bool = False


class IngestionCreateRequest(BaseModel):
    source: str = "all"  # sec_edgar | fred_alfred | market_bars | all
    symbols: list[str] = Field(default_factory=lambda: ["MSFT", "AAPL", "NVDA", "SPY", "QQQ"])
    macro_series: list[str] = Field(default_factory=lambda: ["DFF", "DGS10", "UNRATE", "CPIAUCSL", "VIXCLS"])
    start_date: date = date(2021, 1, 1)
    build_dataset_name: str | None = "us_core_daily"
    run_async: bool = False
    idempotency_key: str | None = None


class WatchlistAddRequest(BaseModel):
    symbol: str
    list_name: str = "Core Watchlist"
    thesis_tag: str | None = None


class CompanyNoteCreateRequest(BaseModel):
    title: str
    markdown_body: str
    tags: list[str] = Field(default_factory=list)


class AiConfigUpdateRequest(BaseModel):
    provider: str = "gemini"  # gemini | openai_compatible | local_deterministic
    model: str | None = "gemini-4-hydrogen"
    api_key: str | None = None
    api_base: str | None = None
    clear_key: bool = False


class AiConnectionTestRequest(BaseModel):
    provider: str | None = None
    model: str | None = None
    api_key: str | None = None
    api_base: str | None = None

