from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


# ============================================================================
# SCHEMA: reference
# ============================================================================


class Security(Base):
    __tablename__ = "securities"
    __table_args__ = (
        CheckConstraint("asset_type IN ('COMMON_STOCK', 'ETF')", name="ck_securities_asset_type"),
        Index("ix_securities_symbol", "canonical_symbol"),
        {"schema": "reference"},
    )

    security_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    canonical_symbol: Mapped[str] = mapped_column(String(24), nullable=False)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    cik: Mapped[str | None] = mapped_column(String(16), unique=True, nullable=True)
    exchange_code: Mapped[str | None] = mapped_column(String(24), nullable=True)
    asset_type: Mapped[str] = mapped_column(String(24), nullable=False, default="COMMON_STOCK")
    sector: Mapped[str | None] = mapped_column(String(120), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(160), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    listed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    delisted_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class SymbolHistory(Base):
    __tablename__ = "symbol_history"
    __table_args__ = (
        CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from",
            name="ck_symbol_history_valid_range",
        ),
        Index("idx_symbol_history_lookup", "symbol", "valid_from", "valid_to"),
        {"schema": "reference"},
    )

    symbol_history_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(24), nullable=False)
    exchange_code: Mapped[str | None] = mapped_column(String(24), nullable=True)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)


class TradingCalendar(Base):
    __tablename__ = "trading_calendar"
    __table_args__ = (
        UniqueConstraint("exchange_code", "calendar_date", name="uq_trading_calendar_day"),
        {"schema": "reference"},
    )

    calendar_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    exchange_code: Mapped[str] = mapped_column(String(16), nullable=False, default="XNYS")
    calendar_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    session_open_et: Mapped[str] = mapped_column(String(8), nullable=False, default="09:30")
    session_close_et: Mapped[str] = mapped_column(String(8), nullable=False, default="16:00")
    is_early_close: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    holiday_name: Mapped[str | None] = mapped_column(String(120), nullable=True)


class UniverseMembership(Base):
    __tablename__ = "universe_membership"
    __table_args__ = (
        Index("idx_universe_pit", "universe_code", "valid_from", "valid_to"),
        {"schema": "reference"},
    )

    membership_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    universe_code: Mapped[str] = mapped_column(String(64), nullable=False)
    universe_name: Mapped[str] = mapped_column(String(160), nullable=False)
    is_pit_historical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=False
    )
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_note: Mapped[str | None] = mapped_column(Text, nullable=True)


# ============================================================================
# SCHEMA: market
# ============================================================================


class DailyBar(Base):
    __tablename__ = "daily_bars"
    __table_args__ = (
        UniqueConstraint(
            "security_id",
            "trade_date",
            "interval",
            "adjustment_method",
            "source_name",
            name="uq_daily_bars_key",
        ),
        CheckConstraint("volume IS NULL OR volume >= 0", name="ck_daily_bars_volume"),
        CheckConstraint(
            "high_raw IS NULL OR low_raw IS NULL OR high_raw >= low_raw",
            name="ck_daily_bars_high_low",
        ),
        Index("idx_daily_bars_security_date", "security_id", "trade_date"),
        {"schema": "market"},
    )

    bar_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(24), nullable=False)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    interval: Mapped[str] = mapped_column(String(8), nullable=False, default="1d")
    open_raw: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    high_raw: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    low_raw: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    close_raw: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    adjusted_close: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    volume: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    adjustment_method: Mapped[str] = mapped_column(
        String(32), nullable=False, default="SPLIT_ADJUSTED"
    )
    session_type: Mapped[str] = mapped_column(String(24), nullable=False, default="REGULAR")
    delay_status: Mapped[str] = mapped_column(String(24), nullable=False, default="EOD_DELAYED")
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_name: Mapped[str] = mapped_column(String(64), nullable=False, default="stooq_eod")
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="VALID")


class CorporateAction(Base):
    __tablename__ = "corporate_actions"
    __table_args__ = (
        CheckConstraint(
            "action_type IN ('SPLIT', 'DIVIDEND', 'MERGER', 'DELISTING', 'OTHER')",
            name="ck_corp_action_type",
        ),
        Index("idx_corp_actions_sec_ex", "security_id", "ex_date"),
        {"schema": "market"},
    )

    action_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(24), nullable=False)
    ex_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    record_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    payable_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    ratio: Mapped[Decimal | None] = mapped_column(Numeric(24, 10), nullable=True)
    cash_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True, default="USD")
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Filing(Base):
    __tablename__ = "filings"
    __table_args__ = (
        Index("idx_filings_security_date", "security_id", "filing_date"),
        {"schema": "market"},
    )

    filing_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    security_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=True
    )
    cik: Mapped[str] = mapped_column(String(16), nullable=False)
    accession_no: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    form_type: Mapped[str] = mapped_column(String(24), nullable=False)
    report_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    filing_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    primary_document: Mapped[str | None] = mapped_column(String(255), nullable=True)
    filing_url: Mapped[str] = mapped_column(Text, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class FilingSection(Base):
    __tablename__ = "filing_sections"
    __table_args__ = (
        UniqueConstraint("accession_no", "section_code", "chunk_index", name="uq_filing_section_chunk"),
        Index("idx_filing_sections_pit", "security_id", "section_code", "available_at"),
        {"schema": "market"},
    )

    section_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    filing_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("market.filings.filing_id"), nullable=True
    )
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=False
    )
    accession_no: Mapped[str] = mapped_column(String(32), nullable=False)
    form_type: Mapped[str] = mapped_column(String(24), nullable=False)
    section_code: Mapped[str] = mapped_column(String(32), nullable=False)  # ITEM_1A_RISK | ITEM_7_MDA | ITEM_2_MDA
    section_title: Mapped[str] = mapped_column(String(160), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text_content: Mapped[str] = mapped_column(Text, nullable=False)
    report_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class FinancialFact(Base):
    __tablename__ = "financial_facts"
    __table_args__ = (
        Index("idx_financial_facts_pit", "security_id", "concept", "available_at"),
        Index("idx_financial_facts_period", "security_id", "period_end"),
        {"schema": "market"},
    )

    fact_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=False
    )
    filing_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("market.filings.filing_id"), nullable=True
    )
    taxonomy: Mapped[str] = mapped_column(String(32), nullable=False, default="us-gaap")
    concept: Mapped[str] = mapped_column(String(128), nullable=False)
    canonical_metric: Mapped[str | None] = mapped_column(String(64), nullable=True)
    statement_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(28, 8), nullable=False)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    fiscal_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fiscal_period: Mapped[str | None] = mapped_column(String(16), nullable=True)
    frame: Mapped[str | None] = mapped_column(String(32), nullable=True)
    filed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accession_no: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dimensions: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class MacroObservation(Base):
    __tablename__ = "macro_observations"
    __table_args__ = (
        UniqueConstraint("series_id", "observation_date", "vintage_date", name="uq_macro_obs_vintage"),
        Index("idx_macro_pit", "series_id", "observation_date", "vintage_date"),
        {"schema": "market"},
    )

    observation_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    series_id: Mapped[str] = mapped_column(String(64), nullable=False)
    series_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    observation_date: Mapped[date] = mapped_column(Date, nullable=False)
    value: Mapped[Decimal | None] = mapped_column(Numeric(28, 10), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    frequency: Mapped[str | None] = mapped_column(String(32), nullable=True)
    realtime_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    realtime_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    vintage_date: Mapped[date] = mapped_column(Date, nullable=False)
    release_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ============================================================================
# SCHEMA: research
# ============================================================================


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_datasets_name_version"),
        {"schema": "research"},
    )

    dataset_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    market: Mapped[str] = mapped_column(String(16), nullable=False, default="US")
    version: Mapped[str] = mapped_column(String(48), nullable=False)
    universe_code: Mapped[str] = mapped_column(String(64), nullable=False, default="US_CORE_OBSERVATION")
    adjustment_method: Mapped[str] = mapped_column(String(32), nullable=False, default="SPLIT_ADJUSTED")
    is_pit_universe: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    storage_uri: Mapped[str] = mapped_column(Text, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(24), nullable=False, default="1.0")
    source_manifest: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    date_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    date_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    row_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    security_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class FactorDefinition(Base):
    __tablename__ = "factor_definitions"
    __table_args__ = {"schema": "research"}

    factor_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    factor_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    formula: Mapped[str] = mapped_column(Text, nullable=False)
    input_fields: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    lookback_spec: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    pit_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    code_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class FactorValue(Base):
    __tablename__ = "factor_values"
    __table_args__ = (
        UniqueConstraint("factor_id", "dataset_id", "security_id", "as_of_date", name="uq_factor_val"),
        Index("idx_factor_values_dataset_date", "factor_id", "dataset_id", "as_of_date"),
        {"schema": "research"},
    )

    factor_value_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    factor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.factor_definitions.factor_id"), nullable=False
    )
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.datasets.dataset_id"), nullable=False
    )
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=False
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_status: Mapped[str] = mapped_column(String(24), nullable=False, default="VALID")


class FactorEvaluation(Base):
    __tablename__ = "factor_evaluations"
    __table_args__ = {"schema": "research"}

    evaluation_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    factor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.factor_definitions.factor_id"), nullable=False
    )
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.datasets.dataset_id"), nullable=False
    )
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    date_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    missing_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ic_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    ic_std: Mapped[float | None] = mapped_column(Float, nullable=True)
    ic_ir: Mapped[float | None] = mapped_column(Float, nullable=True)
    ic_tstat: Mapped[float | None] = mapped_column(Float, nullable=True)
    ic_positive_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    rank_ic_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    rank_ic_std: Mapped[float | None] = mapped_column(Float, nullable=True)
    rank_ic_ir: Mapped[float | None] = mapped_column(Float, nullable=True)
    rank_ic_tstat: Mapped[float | None] = mapped_column(Float, nullable=True)
    rank_ic_positive_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    turnover_mean: Mapped[float | None] = mapped_column(Float, nullable=True)
    long_short_spread_annualized: Mapped[float | None] = mapped_column(Float, nullable=True)
    distribution_stats: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    quantile_returns: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    ic_series: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    split_stability: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    leakage_audit: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Experiment(Base):
    __tablename__ = "experiments"
    __table_args__ = (
        CheckConstraint("train_start <= train_end", name="ck_exp_train_order"),
        CheckConstraint("train_end < valid_start", name="ck_exp_train_valid_gap"),
        CheckConstraint("valid_start <= valid_end", name="ck_exp_valid_order"),
        CheckConstraint("valid_end < test_start", name="ck_exp_valid_test_gap"),
        CheckConstraint("test_start <= test_end", name="ck_exp_test_order"),
        {"schema": "research"},
    )

    experiment_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.datasets.dataset_id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    engine: Mapped[str] = mapped_column(String(32), nullable=False, default="aquila-ml")
    model_type: Mapped[str] = mapped_column(String(48), nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    features: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    label_spec: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    train_start: Mapped[date] = mapped_column(Date, nullable=False)
    train_end: Mapped[date] = mapped_column(Date, nullable=False)
    valid_start: Mapped[date] = mapped_column(Date, nullable=False)
    valid_end: Mapped[date] = mapped_column(Date, nullable=False)
    test_start: Mapped[date] = mapped_column(Date, nullable=False)
    test_end: Mapped[date] = mapped_column(Date, nullable=False)
    purge_days: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    embargo_days: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    random_seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    code_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    environment_lock_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    feature_importance: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    predictions_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    artifact_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_log: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="QUEUED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Strategy(Base):
    __tablename__ = "strategies"
    __table_args__ = {"schema": "research"}

    strategy_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    code_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class BacktestRun(Base):
    __tablename__ = "backtest_runs"
    __table_args__ = (
        CheckConstraint("initial_cash > 0", name="ck_backtest_initial_cash"),
        CheckConstraint("end_date >= start_date", name="ck_backtest_date_order"),
        {"schema": "research"},
    )

    backtest_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(160), nullable=False, default="Top-K Equal Weight Backtest")
    experiment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("research.experiments.experiment_id"), nullable=True
    )
    factor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("research.factor_definitions.factor_id"), nullable=True
    )
    strategy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.strategies.strategy_id"), nullable=False
    )
    dataset_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.datasets.dataset_id"), nullable=False
    )
    benchmark_symbol: Mapped[str] = mapped_column(String(24), nullable=False, default="SPY")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    initial_cash: Mapped[Decimal] = mapped_column(Numeric(20, 2), nullable=False)
    top_k: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    commission_bps: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False, default=Decimal("5.0"))
    slippage_bps: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False, default=Decimal("5.0"))
    rebalance_frequency: Mapped[str] = mapped_column(String(24), nullable=False, default="WEEKLY")
    execution_rule: Mapped[str] = mapped_column(String(32), nullable=False, default="next_open")
    corporate_action_policy: Mapped[str] = mapped_column(
        String(32), nullable=False, default="SPLIT_ADJUSTED"
    )
    survivorship_bias_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    code_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    random_seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    engine_version: Mapped[str] = mapped_column(String(32), nullable=False, default="aquila-bt-1.0.0")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="QUEUED")
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_log: Mapped[str | None] = mapped_column(Text, nullable=True)
    artifact_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class BacktestMetric(Base):
    __tablename__ = "backtest_metrics"
    __table_args__ = {"schema": "research"}

    backtest_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.backtest_runs.backtest_id"), primary_key=True
    )
    metric_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    calculation_version: Mapped[str] = mapped_column(String(24), primary_key=True, default="1.0")
    metric_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    metric_period: Mapped[str | None] = mapped_column(String(32), nullable=True, default="FULL")


class DailyReturn(Base):
    __tablename__ = "daily_returns"
    __table_args__ = {"schema": "research"}

    backtest_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.backtest_runs.backtest_id"), primary_key=True
    )
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    gross_return: Mapped[float | None] = mapped_column(Float, nullable=True)
    strategy_return: Mapped[float | None] = mapped_column(Float, nullable=True)
    benchmark_return: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_return: Mapped[float | None] = mapped_column(Float, nullable=True)
    turnover: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_drag: Mapped[float | None] = mapped_column(Float, nullable=True)
    equity_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    benchmark_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    drawdown: Mapped[float | None] = mapped_column(Float, nullable=True)


class SimulatedFill(Base):
    __tablename__ = "simulated_fills"
    __table_args__ = (
        CheckConstraint("side IN ('BUY', 'SELL')", name="ck_sim_fill_side"),
        CheckConstraint("simulation = 1 OR simulation IS TRUE", name="ck_sim_fill_only"),
        {"schema": "research"},
    )

    fill_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    backtest_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("research.backtest_runs.backtest_id"), nullable=True
    )
    portfolio_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(24), nullable=False)
    signal_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    fill_price: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    commission: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=Decimal("0"))
    slippage: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=Decimal("0"))
    execution_rule: Mapped[str] = mapped_column(String(32), nullable=False, default="next_open")
    simulation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Portfolio(Base):
    __tablename__ = "portfolios"
    __table_args__ = {"schema": "research"}

    portfolio_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    base_currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    initial_cash: Mapped[Decimal] = mapped_column(Numeric(20, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class PortfolioTransaction(Base):
    __tablename__ = "portfolio_transactions"
    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('BUY', 'SELL', 'DIVIDEND', 'SPLIT', 'CASH_ADJUST')",
            name="ck_portfolio_tx_type",
        ),
        CheckConstraint("simulation = 1 OR simulation IS TRUE", name="ck_portfolio_tx_sim"),
        Index("idx_portfolio_tx_date", "portfolio_id", "trade_date"),
        {"schema": "research"},
    )

    transaction_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    portfolio_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.portfolios.portfolio_id"), nullable=False
    )
    security_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=True
    )
    symbol: Mapped[str | None] = mapped_column(String(24), nullable=True)
    transaction_type: Mapped[str] = mapped_column(String(24), nullable=False)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    price: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    split_ratio: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    fees: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=Decimal("0"))
    cash_amount: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="MANUAL_SIMULATION")
    simulation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class PortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"
    __table_args__ = (
        UniqueConstraint("portfolio_id", "snapshot_date", name="uq_portfolio_snapshot_day"),
        Index("idx_portfolio_snapshots_date", "portfolio_id", "snapshot_date"),
        {"schema": "research"},
    )

    snapshot_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    portfolio_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research.portfolios.portfolio_id"), nullable=False
    )
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False)
    cash_balance: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    positions_value: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    total_equity: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    net_external_flow: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False, default=Decimal("0"))
    units_outstanding: Mapped[Decimal] = mapped_column(Numeric(24, 8), nullable=False)
    unit_nav: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    twr_cumulative: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


# ============================================================================
# SCHEMA: ai
# ============================================================================


class AgentRun(Base):
    __tablename__ = "agent_runs"
    __table_args__ = {"schema": "ai"}

    agent_run_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    task_type: Mapped[str] = mapped_column(String(48), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    subject_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    subject_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    workflow_engine: Mapped[str] = mapped_column(String(32), nullable=False, default="research_director")
    model_provider: Mapped[str | None] = mapped_column(String(48), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(32), nullable=True, default="1.0.0")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="QUEUED")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    artifact_uri: Mapped[str | None] = mapped_column(Text, nullable=True)


class ToolCallLog(Base):
    __tablename__ = "tool_calls"
    __table_args__ = {"schema": "ai"}

    tool_call_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    agent_run_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ai.agent_runs.agent_run_id"), nullable=False
    )
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    arguments_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    result_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="SUCCEEDED")
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class ResearchReport(Base):
    __tablename__ = "research_reports"
    __table_args__ = {"schema": "ai"}

    report_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    agent_run_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ai.agent_runs.agent_run_id"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    report_type: Mapped[str] = mapped_column(String(48), nullable=False, default="COMPANY_BRIEF")
    subject_symbol: Mapped[str | None] = mapped_column(String(24), nullable=True)
    as_of_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")
    structured_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    markdown_content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    markdown_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    obsidian_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResearchEvidence(Base):
    __tablename__ = "research_evidence"
    __table_args__ = {"schema": "ai"}

    evidence_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    report_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ai.research_reports.report_id"), nullable=False
    )
    claim_id: Mapped[str] = mapped_column(String(64), nullable=False)
    claim_category: Mapped[str] = mapped_column(String(32), nullable=False, default="FACT")
    claim_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_type: Mapped[str] = mapped_column(String(48), nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_document_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    dataset_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("research.datasets.dataset_id"), nullable=True
    )
    query_parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    source_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="VERIFIED")


# ============================================================================
# SCHEMA: system
# ============================================================================


class DataSourceRecord(Base):
    __tablename__ = "data_sources"
    __table_args__ = {"schema": "system"}

    source_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    base_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    delay_policy: Mapped[str] = mapped_column(String(64), nullable=False, default="EOD_OR_OFFICIAL_FILING")
    license_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="READY")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IntegrationRecord(Base):
    __tablename__ = "integrations"
    __table_args__ = {"schema": "system"}

    integration_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(160), nullable=False)
    priority: Mapped[str] = mapped_column(String(8), nullable=False, default="P1")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_VERIFIED")
    version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    endpoint_or_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED', 'CANCEL_REQUESTED', 'CANCELLED')",
            name="ck_jobs_status",
        ),
        Index("idx_jobs_status_created", "status", "created_at"),
        {"schema": "system"},
    )

    job_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    job_type: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="QUEUED")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    result_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    stderr_log: Mapped[str | None] = mapped_column(Text, nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    __table_args__ = {"schema": "system"}

    ingestion_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("system.jobs.job_id"), nullable=True
    )
    source_code: Mapped[str] = mapped_column(String(48), nullable=False)
    scope: Mapped[str] = mapped_column(String(64), nullable=False)
    symbols_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="RUNNING")
    rows_written: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bronze_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    silver_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class QualityCheck(Base):
    __tablename__ = "quality_checks"
    __table_args__ = {"schema": "system"}

    check_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    ingestion_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("system.ingestion_runs.ingestion_id"), nullable=True
    )
    dataset_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("research.datasets.dataset_id"), nullable=True
    )
    check_name: Mapped[str] = mapped_column(String(80), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="ERROR")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PASSED")
    checked_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"
    __table_args__ = (
        UniqueConstraint("security_id", "list_name", name="uq_watchlist_security_list"),
        {"schema": "system"},
    )

    item_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(24), nullable=False)
    list_name: Mapped[str] = mapped_column(String(64), nullable=False, default="Core Watchlist")
    thesis_tag: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class CompanyNote(Base):
    __tablename__ = "company_notes"
    __table_args__ = {"schema": "system"}

    note_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    security_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("reference.securities.security_id"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(24), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    markdown_body: Mapped[str] = mapped_column(Text, nullable=False)
    tags_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class SavedScreener(Base):
    __tablename__ = "saved_screeners"
    __table_args__ = {"schema": "system"}

    screener_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    universe_code: Mapped[str] = mapped_column(String(64), nullable=False, default="US_CORE_OBSERVATION")
    criteria_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    last_match_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
