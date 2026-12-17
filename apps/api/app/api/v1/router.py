from __future__ import annotations

from datetime import date, datetime, time as dtime, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from adapters.fred.vintage import filter_macro_point_in_time
from adapters.gnucash.csv_mapper import export_portfolio_to_gnucash_csv
from adapters.knowledge_rag.obsidian_rag import (
    export_markdown_to_obsidian,
    search_obsidian_knowledge_base,
)
from adapters.llm.gemini_client import GeminiAdapter, OpenAICompatibleAdapter
from app.api.v1.schemas import (
    AiConfigUpdateRequest,
    AiConnectionTestRequest,
    BacktestCreateRequest,
    CompanyNoteCreateRequest,
    DatasetBuildRequest,
    ExperimentCreateRequest,
    FactorEvaluateRequest,
    IngestionCreateRequest,
    ObsidianExportRequest,
    PortfolioCreateRequest,
    PortfolioTransactionRequest,
    ReportReviewRequest,
    ResearchRunRequest,
    ScreenerRunRequest,
    WatchlistAddRequest,
)
from app.core.config import get_settings
from app.core.errors import AquilaError
from app.core.security import SCREENER_ALLOWED_FIELDS, SCREENER_ALLOWED_OPERATORS
from app.db.session import db_runtime, get_db, get_session_factory
from app.models.entities import (
    AgentRun,
    BacktestMetric,
    BacktestRun,
    CompanyNote,
    CorporateAction,
    DailyBar,
    DailyReturn,
    DataSourceRecord,
    Dataset,
    Experiment,
    FactorDefinition,
    FactorEvaluation,
    Filing,
    FinancialFact,
    IngestionRun,
    Job,
    MacroObservation,
    Portfolio,
    QualityCheck,
    ResearchEvidence,
    ResearchReport,
    SavedScreener,
    Security,
    SimulatedFill,
    Strategy,
    SymbolHistory,
    ToolCallLog,
    WatchlistItem,
)
from app.services.ai_config_store import (
    get_public_ai_status,
    resolve_ai_config,
    save_local_ai_config,
)
from app.services.ai_research import READ_ONLY_TOOL_SCHEMAS, execute_ai_research_run
from app.services.backtest_engine import run_backtest
from app.services.data_pipeline import (
    build_research_dataset,
    ingest_fred_macro,
    ingest_market_bars,
    ingest_sec_for_symbol,
    query_parquet_summary_duckdb,
    resolve_security,
)
from app.services.factor_engine import compute_factor_correlation_matrix, evaluate_factor
from app.services.integration_hub import probe_all_integrations
from app.services.job_manager import JobContext, job_manager, serialize_job
from app.services.model_engine import run_model_experiment
from app.services.portfolio_ledger import rebuild_portfolio_ledger, record_simulated_transaction
from app.services.screener_service import compute_security_snapshot, execute_screener

router = APIRouter(prefix="/api/v1")
NY_TZ = ZoneInfo("America/New_York")


def _us_market_session_info() -> dict[str, Any]:
    now_utc = datetime.now(timezone.utc)
    now_et = now_utc.astimezone(NY_TZ)
    weekday = now_et.weekday()
    t = now_et.time()
    if weekday >= 5:
        session = "CLOSED_WEEKEND"
    elif dtime(4, 0) <= t < dtime(9, 30):
        session = "PRE_MARKET"
    elif dtime(9, 30) <= t < dtime(16, 0):
        session = "REGULAR_TRADING"
    elif dtime(16, 0) <= t < dtime(20, 0):
        session = "AFTER_HOURS"
    else:
        session = "OVERNIGHT_CLOSED"
    return {
        "utc_now": now_utc.isoformat(),
        "new_york_now": now_et.isoformat(),
        "timezone_display": "America/New_York",
        "session_state": session,
        "live_trading_enabled": False,
        "data_feed_mode": "EOD_DELAYED_AND_OFFICIAL_FILINGS",
    }


def _compute_technical_indicators(bars_df: pd.DataFrame) -> pd.DataFrame:
    df = bars_df.copy()
    c = df["close"].astype(float)
    df["sma_20"] = c.rolling(20, min_periods=20).mean()
    df["sma_60"] = c.rolling(60, min_periods=60).mean()
    df["ema_20"] = c.ewm(span=20, adjust=False).mean()

    delta = c.diff()
    gain = delta.clip(lower=0).rolling(14, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).rolling(14, min_periods=14).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi_14"] = 100.0 - (100.0 / (1.0 + rs))

    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]
    return df


# ============================================================================
# 1. Health, Dashboard & Integrations
# ============================================================================


@router.get("/health")
def get_health(db: Session = Depends(get_db)) -> dict[str, Any]:
    sec_count = db.scalar(select(func.count()).select_from(Security)) or 0
    bar_count = db.scalar(select(func.count()).select_from(DailyBar)) or 0
    fact_count = db.scalar(select(func.count()).select_from(FinancialFact)) or 0
    ds_count = db.scalar(select(func.count()).select_from(Dataset)) or 0
    return {
        "status": "ok",
        "product": "AQUILA",
        "version": "1.0.0",
        "market_session": _us_market_session_info(),
        "database": {
            "dialect": db_runtime.dialect_name,
            "fallback_active": db_runtime.fallback_active,
            "fallback_reason": db_runtime.fallback_reason,
        },
        "ai_engine": get_public_ai_status(),
        "counts": {
            "securities": sec_count,
            "daily_bars": bar_count,
            "financial_facts": fact_count,
            "datasets": ds_count,
        },
    }


@router.get("/dashboard")
def get_dashboard(db: Session = Depends(get_db)) -> dict[str, Any]:
    latest_bar_date = db.scalar(select(func.max(DailyBar.trade_date)))
    latest_filing_date = db.scalar(select(func.max(Filing.filing_date)))
    latest_macro_date = db.scalar(select(func.max(MacroObservation.observation_date)))

    counts = {
        "securities": db.scalar(select(func.count()).select_from(Security)) or 0,
        "ingested_symbols": db.scalar(select(func.count(func.distinct(DailyBar.security_id)))) or 0,
        "daily_bars": db.scalar(select(func.count()).select_from(DailyBar)) or 0,
        "sec_filings": db.scalar(select(func.count()).select_from(Filing)) or 0,
        "financial_facts": db.scalar(select(func.count()).select_from(FinancialFact)) or 0,
        "macro_observations": db.scalar(select(func.count()).select_from(MacroObservation)) or 0,
        "datasets": db.scalar(select(func.count()).select_from(Dataset)) or 0,
        "experiments": db.scalar(select(func.count()).select_from(Experiment)) or 0,
        "backtests": db.scalar(select(func.count()).select_from(BacktestRun)) or 0,
        "research_reports": db.scalar(select(func.count()).select_from(ResearchReport)) or 0,
    }

    watchlist_rows = db.scalars(select(WatchlistItem).order_by(WatchlistItem.created_at.asc())).all()
    watchlist_cards: list[dict[str, Any]] = []
    for w in watchlist_rows:
        sec = db.get(Security, w.security_id)
        if not sec:
            continue
        bars = db.scalars(
            select(DailyBar)
            .where(DailyBar.security_id == sec.security_id)
            .order_by(desc(DailyBar.trade_date))
            .limit(2)
        ).all()
        if bars:
            c0 = float(bars[0].close_raw or 0.0)
            c1 = float(bars[1].close_raw or c0) if len(bars) > 1 else c0
            chg = ((c0 / c1) - 1.0) if c1 > 0 else 0.0
            watchlist_cards.append(
                {
                    "symbol": sec.canonical_symbol,
                    "company_name": sec.company_name,
                    "sector": sec.sector,
                    "thesis_tag": w.thesis_tag,
                    "latest_close": round(c0, 2),
                    "daily_change_pct": round(chg, 6),
                    "trade_date": bars[0].trade_date.isoformat(),
                    "delay_status": bars[0].delay_status,
                    "source_name": bars[0].source_name,
                }
            )
        else:
            watchlist_cards.append(
                {
                    "symbol": sec.canonical_symbol,
                    "company_name": sec.company_name,
                    "sector": sec.sector,
                    "thesis_tag": w.thesis_tag,
                    "latest_close": None,
                    "daily_change_pct": None,
                    "trade_date": None,
                    "delay_status": "NO_DATA",
                    "source_name": None,
                }
            )

    sources = db.scalars(select(DataSourceRecord).order_by(DataSourceRecord.code.asc())).all()
    recent_jobs = db.scalars(select(Job).order_by(desc(Job.created_at)).limit(8)).all()
    recent_ingestions = db.scalars(select(IngestionRun).order_by(desc(IngestionRun.started_at)).limit(8)).all()
    recent_backtests = db.scalars(select(BacktestRun).order_by(desc(BacktestRun.created_at)).limit(5)).all()

    return {
        "market_session": _us_market_session_info(),
        "freshness": {
            "latest_bar_date": latest_bar_date.isoformat() if latest_bar_date else None,
            "latest_filing_date": latest_filing_date.isoformat() if latest_filing_date else None,
            "latest_macro_date": latest_macro_date.isoformat() if latest_macro_date else None,
        },
        "counts": counts,
        "watchlist": watchlist_cards,
        "data_sources": [
            {
                "code": s.code,
                "name": s.name,
                "category": s.category,
                "delay_policy": s.delay_policy,
                "status": s.status,
                "last_success_at": s.last_success_at.isoformat() if s.last_success_at else None,
            }
            for s in sources
        ],
        "recent_jobs": [serialize_job(j) for j in recent_jobs],
        "recent_ingestions": [
            {
                "ingestion_id": r.ingestion_id,
                "source_code": r.source_code,
                "scope": r.scope,
                "symbols": r.symbols_json,
                "status": r.status,
                "rows_written": r.rows_written,
                "error_summary": r.error_summary,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            }
            for r in recent_ingestions
        ],
        "recent_backtests": [
            {
                "backtest_id": b.backtest_id,
                "name": b.name,
                "benchmark_symbol": b.benchmark_symbol,
                "start_date": b.start_date.isoformat(),
                "end_date": b.end_date.isoformat(),
                "status": b.status,
                "metrics": (b.summary_json or {}).get("metrics", {}),
            }
            for b in recent_backtests
        ],
    }


@router.get("/integrations")
def get_integrations(db: Session = Depends(get_db)) -> dict[str, Any]:
    items = probe_all_integrations(db)
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "count": len(items),
        "integrations": items,
    }


# ============================================================================
# 2. Market Intelligence & Macro
# ============================================================================


@router.get("/market/overview")
def get_market_overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    benchmarks: list[dict[str, Any]] = []
    for sym in ("SPY", "QQQ", "DIA", "IWM"):
        sec = db.scalar(select(Security).where(Security.canonical_symbol == sym))
        if not sec:
            continue
        bars = db.scalars(
            select(DailyBar)
            .where(DailyBar.security_id == sec.security_id)
            .order_by(desc(DailyBar.trade_date))
            .limit(22)
        ).all()
        if bars:
            c0 = float(bars[0].close_raw or 0.0)
            c1 = float(bars[1].close_raw or c0) if len(bars) > 1 else c0
            c20 = float(bars[-1].close_raw or c0)
            benchmarks.append(
                {
                    "symbol": sym,
                    "name": sec.company_name,
                    "close": round(c0, 2),
                    "change_1d": round((c0 / c1) - 1.0, 6) if c1 > 0 else 0.0,
                    "change_20d": round((c0 / c20) - 1.0, 6) if c20 > 0 else 0.0,
                    "trade_date": bars[0].trade_date.isoformat(),
                    "currency": bars[0].currency,
                    "delay_status": bars[0].delay_status,
                    "source_name": bars[0].source_name,
                }
            )
        else:
            benchmarks.append(
                {
                    "symbol": sym,
                    "name": sec.company_name,
                    "close": None,
                    "change_1d": None,
                    "change_20d": None,
                    "trade_date": None,
                    "currency": "USD",
                    "delay_status": "NOT_INGESTED",
                    "source_name": None,
                }
            )

    macro_cards: list[dict[str, Any]] = []
    for sid in ("DFF", "DGS10", "DGS2", "UNRATE", "CPIAUCSL", "PCEPI", "GDPC1", "VIXCLS"):
        obs = db.scalars(
            select(MacroObservation)
            .where(MacroObservation.series_id == sid)
            .order_by(desc(MacroObservation.observation_date), desc(MacroObservation.vintage_date))
            .limit(2)
        ).all()
        if obs:
            v0 = float(obs[0].value) if obs[0].value is not None else None
            v1 = float(obs[1].value) if (len(obs) > 1 and obs[1].value is not None) else None
            macro_cards.append(
                {
                    "series_id": sid,
                    "title": obs[0].series_title or sid,
                    "latest_value": round(v0, 4) if v0 is not None else None,
                    "previous_value": round(v1, 4) if v1 is not None else None,
                    "unit": obs[0].unit,
                    "frequency": obs[0].frequency,
                    "observation_date": obs[0].observation_date.isoformat(),
                    "vintage_date": obs[0].vintage_date.isoformat(),
                    "source_url": obs[0].source_url,
                }
            )
        else:
            macro_cards.append(
                {
                    "series_id": sid,
                    "title": sid,
                    "latest_value": None,
                    "previous_value": None,
                    "unit": None,
                    "frequency": None,
                    "observation_date": None,
                    "vintage_date": None,
                    "source_url": None,
                }
            )

    return {
        "market_session": _us_market_session_info(),
        "benchmarks": benchmarks,
        "macro_indicators": macro_cards,
    }


@router.get("/market/bars/{symbol}")
def get_market_bars(
    symbol: str,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=400, ge=10, le=2500),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sec = resolve_security(db, symbol)
    stmt = select(DailyBar).where(DailyBar.security_id == sec.security_id)
    if start_date:
        stmt = stmt.where(DailyBar.trade_date >= start_date)
    if end_date:
        stmt = stmt.where(DailyBar.trade_date <= end_date)
    rows = db.scalars(stmt.order_by(desc(DailyBar.trade_date)).limit(limit)).all()
    if not rows:
        return {
            "security_id": sec.security_id,
            "symbol": sec.canonical_symbol,
            "company_name": sec.company_name,
            "currency": sec.currency,
            "status": "EMPTY",
            "bars": [],
            "corporate_actions": [],
        }

    ordered = list(reversed(rows))
    df = pd.DataFrame(
        [
            {
                "time": b.trade_date.isoformat(),
                "open": float(b.open_raw or 0.0),
                "high": float(b.high_raw or 0.0),
                "low": float(b.low_raw or 0.0),
                "close": float(b.close_raw or 0.0),
                "adjusted_close": float(b.adjusted_close or b.close_raw or 0.0),
                "volume": int(b.volume or 0),
            }
            for b in ordered
        ]
    )
    df = _compute_technical_indicators(df)
    df = df.replace({np.nan: None})

    actions = db.scalars(
        select(CorporateAction)
        .where(CorporateAction.security_id == sec.security_id)
        .order_by(desc(CorporateAction.ex_date))
        .limit(30)
    ).all()

    last_bar = ordered[-1]
    return {
        "security_id": sec.security_id,
        "symbol": sec.canonical_symbol,
        "company_name": sec.company_name,
        "currency": last_bar.currency,
        "interval": last_bar.interval,
        "adjustment_method": last_bar.adjustment_method,
        "session_type": last_bar.session_type,
        "delay_status": last_bar.delay_status,
        "source_name": last_bar.source_name,
        "last_trade_date": last_bar.trade_date.isoformat(),
        "ingested_at": last_bar.ingested_at.isoformat() if last_bar.ingested_at else None,
        "tradingview_attribution": "Charts powered by TradingView Lightweight Charts (Apache-2.0)",
        "bars": df.to_dict(orient="records"),
        "corporate_actions": [
            {
                "action_type": a.action_type,
                "ex_date": a.ex_date.isoformat() if a.ex_date else None,
                "ratio": float(a.ratio) if a.ratio is not None else None,
                "cash_amount": float(a.cash_amount) if a.cash_amount is not None else None,
                "currency": a.currency,
            }
            for a in actions
        ],
    }


@router.get("/market/macro")
def get_macro_series_endpoint(
    series_id: str = "DGS10",
    as_of_date: date | None = None,
    limit: int = Query(default=250, ge=5, le=2000),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sid = series_id.strip().upper()
    rows = db.scalars(
        select(MacroObservation)
        .where(MacroObservation.series_id == sid)
        .order_by(MacroObservation.observation_date.asc())
    ).all()
    if not rows:
        return {"series_id": sid, "observations": [], "status": "EMPTY"}

    cutoff = as_of_date or datetime.now(timezone.utc).date()
    raw_list = [
        {
            "series_id": r.series_id,
            "series_title": r.series_title,
            "observation_date": r.observation_date,
            "value": float(r.value) if r.value is not None else None,
            "unit": r.unit,
            "frequency": r.frequency,
            "vintage_date": r.vintage_date,
            "source_url": r.source_url,
        }
        for r in rows
    ]
    pit = filter_macro_point_in_time(raw_list, cutoff)[-limit:]
    return {
        "series_id": sid,
        "title": rows[-1].series_title or sid,
        "unit": rows[-1].unit,
        "frequency": rows[-1].frequency,
        "as_of_date": cutoff.isoformat(),
        "observations": [
            {
                "date": p["observation_date"].isoformat(),
                "value": p["value"],
                "vintage_date": p["vintage_date"].isoformat(),
                "source_url": p["source_url"],
            }
            for p in pit
        ],
    }


# ============================================================================
# 3. Securities Search, Company Research, Filings, Watchlist & Notes
# ============================================================================


@router.get("/securities/search")
def search_securities(
    q: str = Query(default="", description="Symbol, historical ticker, company name, or CIK"),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    term = q.strip()
    if not term:
        rows = db.scalars(select(Security).order_by(Security.canonical_symbol.asc()).limit(limit)).all()
    else:
        pat = f"%{term}%"
        hist_sec_ids = db.scalars(
            select(SymbolHistory.security_id).where(SymbolHistory.symbol.ilike(pat))
        ).all()
        conditions = [
            Security.canonical_symbol.ilike(pat),
            Security.company_name.ilike(pat),
            Security.cik.ilike(pat),
        ]
        if hist_sec_ids:
            conditions.append(Security.security_id.in_(hist_sec_ids))
        rows = db.scalars(
            select(Security)
            .where(or_(*conditions))
            .order_by(Security.canonical_symbol.asc())
            .limit(limit)
        ).all()

    return {
        "count": len(rows),
        "results": [
            {
                "security_id": s.security_id,
                "symbol": s.canonical_symbol,
                "company_name": s.company_name,
                "cik": s.cik,
                "exchange_code": s.exchange_code,
                "asset_type": s.asset_type,
                "sector": s.sector,
                "industry": s.industry,
                "currency": s.currency,
            }
            for s in rows
        ],
    }


@router.get("/companies/{symbol}")
def get_company_overview(symbol: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    sec = resolve_security(db, symbol)
    snap = compute_security_snapshot(db, sec)
    hist = db.scalars(
        select(SymbolHistory)
        .where(SymbolHistory.security_id == sec.security_id)
        .order_by(SymbolHistory.valid_from.desc())
    ).all()
    in_watchlist = (
        db.scalar(select(WatchlistItem).where(WatchlistItem.security_id == sec.security_id)) is not None
    )
    notes = db.scalars(
        select(CompanyNote)
        .where(CompanyNote.security_id == sec.security_id)
        .order_by(desc(CompanyNote.updated_at))
    ).all()
    reports = db.scalars(
        select(ResearchReport)
        .where(ResearchReport.subject_symbol == sec.canonical_symbol)
        .order_by(desc(ResearchReport.created_at))
        .limit(5)
    ).all()

    return {
        "security_id": sec.security_id,
        "canonical_symbol": sec.canonical_symbol,
        "company_name": sec.company_name,
        "cik": sec.cik,
        "exchange_code": sec.exchange_code,
        "asset_type": sec.asset_type,
        "sector": sec.sector,
        "industry": sec.industry,
        "currency": sec.currency,
        "status": sec.status,
        "in_watchlist": in_watchlist,
        "symbol_history": [
            {
                "symbol": h.symbol,
                "valid_from": h.valid_from.isoformat(),
                "valid_to": h.valid_to.isoformat() if h.valid_to else None,
            }
            for h in hist
        ],
        "snapshot_metrics": snap,
        "metric_definitions": {
            "pe_ratio": "Market Cap / Annualized PIT Net Income (positive earnings only; USD)",
            "pb_ratio": "Market Cap / Latest Disclosed PIT Stockholders' Equity (USD)",
            "roe": "Annualized PIT Net Income / Positive PIT Stockholders' Equity",
            "revenue_growth_yoy": "(PIT Revenue_t - PIT Revenue_{t-1Y}) / |PIT Revenue_{t-1Y}|",
            "gross_margin": "PIT Gross Profit / PIT Revenue",
            "net_margin": "PIT Net Income / PIT Revenue",
        },
        "notes": [
            {
                "note_id": n.note_id,
                "title": n.title,
                "markdown_body": n.markdown_body,
                "tags": n.tags_json,
                "updated_at": n.updated_at.isoformat(),
            }
            for n in notes
        ],
        "recent_reports": [
            {
                "report_id": r.report_id,
                "title": r.title,
                "as_of_date": r.as_of_date.isoformat() if r.as_of_date else None,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
            }
            for r in reports
        ],
    }


@router.get("/companies/{symbol}/financials")
def get_company_financials(
    symbol: str,
    as_of_date: date | None = None,
    statement_type: str | None = None,
    limit: int = Query(default=150, ge=10, le=1000),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sec = resolve_security(db, symbol)
    stmt = select(FinancialFact).where(FinancialFact.security_id == sec.security_id)
    if as_of_date:
        cutoff_ts = datetime.combine(as_of_date, dtime(23, 59, 59), tzinfo=timezone.utc)
        stmt = stmt.where(FinancialFact.available_at <= cutoff_ts)
    if statement_type:
        stmt = stmt.where(FinancialFact.statement_type == statement_type.upper())

    facts = db.scalars(
        stmt.order_by(desc(FinancialFact.period_end), desc(FinancialFact.available_at)).limit(limit)
    ).all()

    grouped: dict[str, list[dict[str, Any]]] = {
        "INCOME_STATEMENT": [],
        "BALANCE_SHEET": [],
        "CASH_FLOW": [],
        "SHARES": [],
    }
    for f in facts:
        row = {
            "fact_id": f.fact_id,
            "taxonomy": f.taxonomy,
            "concept": f.concept,
            "canonical_metric": f.canonical_metric,
            "unit": f.unit,
            "value": float(f.value),
            "period_start": f.period_start.isoformat() if f.period_start else None,
            "period_end": f.period_end.isoformat(),
            "fiscal_year": f.fiscal_year,
            "fiscal_period": f.fiscal_period,
            "filed_at": f.filed_at.isoformat() if f.filed_at else None,
            "available_at": f.available_at.isoformat(),
            "accession_no": f.accession_no,
            "form": (f.dimensions or {}).get("form"),
            "source_url": f.source_url,
        }
        grouped.setdefault(f.statement_type or "OTHER", []).append(row)

    return {
        "security_id": sec.security_id,
        "symbol": sec.canonical_symbol,
        "cik": sec.cik,
        "pit_cutoff": as_of_date.isoformat() if as_of_date else None,
        "total_facts": len(facts),
        "statements": grouped,
    }


@router.get("/companies/{symbol}/filings")
def get_company_filings(
    symbol: str,
    form_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sec = resolve_security(db, symbol)
    stmt = select(Filing).where(Filing.security_id == sec.security_id)
    if form_type:
        stmt = stmt.where(Filing.form_type == form_type.upper())
    rows = db.scalars(stmt.order_by(desc(Filing.filing_date)).limit(limit)).all()
    return {
        "security_id": sec.security_id,
        "symbol": sec.canonical_symbol,
        "cik": sec.cik,
        "count": len(rows),
        "filings": [
            {
                "filing_id": f.filing_id,
                "accession_no": f.accession_no,
                "form_type": f.form_type,
                "report_date": f.report_date.isoformat() if f.report_date else None,
                "filing_date": f.filing_date.isoformat() if f.filing_date else None,
                "accepted_at": f.accepted_at.isoformat() if f.accepted_at else None,
                "primary_document": f.primary_document,
                "filing_url": f.filing_url,
            }
            for f in rows
        ],
    }


@router.post("/companies/{symbol}/notes")
def create_company_note(
    symbol: str,
    req: CompanyNoteCreateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sec = resolve_security(db, symbol)
    note = CompanyNote(
        security_id=sec.security_id,
        symbol=sec.canonical_symbol,
        title=req.title,
        markdown_body=req.markdown_body,
        tags_json=req.tags,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return {
        "note_id": note.note_id,
        "symbol": note.symbol,
        "title": note.title,
        "markdown_body": note.markdown_body,
        "tags": note.tags_json,
        "updated_at": note.updated_at.isoformat(),
    }


@router.post("/watchlist")
def add_to_watchlist(req: WatchlistAddRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    sec = resolve_security(db, req.symbol)
    existing = db.scalar(
        select(WatchlistItem).where(
            WatchlistItem.security_id == sec.security_id,
            WatchlistItem.list_name == req.list_name,
        )
    )
    if existing:
        existing.thesis_tag = req.thesis_tag
        db.commit()
        return {"status": "updated", "symbol": sec.canonical_symbol}
    item = WatchlistItem(
        security_id=sec.security_id,
        symbol=sec.canonical_symbol,
        list_name=req.list_name,
        thesis_tag=req.thesis_tag,
    )
    db.add(item)
    db.commit()
    return {"status": "added", "symbol": sec.canonical_symbol}


@router.delete("/watchlist/{symbol}")
def remove_from_watchlist(symbol: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    sec = resolve_security(db, symbol)
    items = db.scalars(select(WatchlistItem).where(WatchlistItem.security_id == sec.security_id)).all()
    for it in items:
        db.delete(it)
    db.commit()
    return {"status": "removed", "symbol": sec.canonical_symbol}


# ============================================================================
# 4. Screener (Whitelisted Parameterized Screening)
# ============================================================================


@router.get("/screeners")
def list_screeners_and_schema(db: Session = Depends(get_db)) -> dict[str, Any]:
    saved = db.scalars(select(SavedScreener).order_by(desc(SavedScreener.created_at))).all()
    return {
        "allowed_fields": SCREENER_ALLOWED_FIELDS,
        "allowed_operators": sorted(SCREENER_ALLOWED_OPERATORS),
        "saved_screeners": [
            {
                "screener_id": s.screener_id,
                "name": s.name,
                "universe_code": s.universe_code,
                "criteria": s.criteria_json,
                "last_match_count": s.last_match_count,
                "last_run_at": s.last_run_at.isoformat() if s.last_run_at else None,
            }
            for s in saved
        ],
    }


@router.post("/screeners")
def run_screener_endpoint(req: ScreenerRunRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return execute_screener(
        db=db,
        rules=[r.model_dump() for r in req.rules],
        logic=req.logic,
        universe_code=req.universe_code,
        only_with_prices=req.only_with_prices,
        save_name=req.save_name,
    )


# ============================================================================
# 5. Datasets, Factor Lab, Model Lab & Backtests
# ============================================================================


@router.get("/datasets")
def list_datasets(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(Dataset).order_by(desc(Dataset.created_at))).all()
    return {
        "count": len(rows),
        "datasets": [
            {
                "dataset_id": d.dataset_id,
                "name": d.name,
                "version": d.version,
                "universe_code": d.universe_code,
                "adjustment_method": d.adjustment_method,
                "is_pit_universe": d.is_pit_universe,
                "date_start": d.date_start.isoformat() if d.date_start else None,
                "date_end": d.date_end.isoformat() if d.date_end else None,
                "row_count": d.row_count,
                "security_count": d.security_count,
                "content_hash": d.content_hash,
                "source_manifest": d.source_manifest,
                "storage_uri": d.storage_uri,
                "created_at": d.created_at.isoformat(),
            }
            for d in rows
        ],
    }


@router.post("/datasets")
def create_dataset_endpoint(req: DatasetBuildRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    ds = build_research_dataset(
        db=db,
        name=req.name,
        symbols=req.symbols,
        adjustment_method=req.adjustment_method,
        universe_code=req.universe_code,
    )
    return {
        "dataset_id": ds.dataset_id,
        "name": ds.name,
        "version": ds.version,
        "row_count": ds.row_count,
        "security_count": ds.security_count,
        "date_start": ds.date_start.isoformat() if ds.date_start else None,
        "date_end": ds.date_end.isoformat() if ds.date_end else None,
        "storage_uri": ds.storage_uri,
    }


@router.get("/datasets/{dataset_id}/summary")
def get_dataset_duckdb_summary(dataset_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise AquilaError("DATASET_NOT_FOUND", f"Dataset '{dataset_id}' not found.", status_code=404)
    return {
        "dataset_id": ds.dataset_id,
        "name": ds.name,
        "version": ds.version,
        "duckdb_symbol_summary": query_parquet_summary_duckdb(ds.storage_uri),
    }


@router.get("/factors")
def list_factors(db: Session = Depends(get_db)) -> dict[str, Any]:
    factors = db.scalars(select(FactorDefinition).order_by(FactorDefinition.category.asc())).all()
    evals = db.scalars(select(FactorEvaluation).order_by(desc(FactorEvaluation.created_at)).limit(25)).all()
    factor_map = {f.factor_id: f for f in factors}
    return {
        "factors": [
            {
                "factor_id": f.factor_id,
                "factor_name": f.factor_name,
                "display_name": f.display_name,
                "category": f.category,
                "description": f.description,
                "formula": f.formula,
                "input_fields": f.input_fields,
                "lookback_spec": f.lookback_spec,
                "pit_required": f.pit_required,
                "code_version": f.code_version,
            }
            for f in factors
        ],
        "recent_evaluations": [
            {
                "evaluation_id": e.evaluation_id,
                "factor_id": e.factor_id,
                "factor_name": factor_map[e.factor_id].factor_name if e.factor_id in factor_map else e.factor_id,
                "display_name": factor_map[e.factor_id].display_name if e.factor_id in factor_map else e.factor_id,
                "dataset_id": e.dataset_id,
                "horizon_days": e.horizon_days,
                "start_date": e.start_date.isoformat(),
                "end_date": e.end_date.isoformat(),
                "sample_count": e.sample_count,
                "date_count": e.date_count,
                "missing_rate": e.missing_rate,
                "ic_mean": e.ic_mean,
                "ic_ir": e.ic_ir,
                "ic_tstat": e.ic_tstat,
                "ic_positive_ratio": e.ic_positive_ratio,
                "rank_ic_mean": e.rank_ic_mean,
                "rank_ic_ir": e.rank_ic_ir,
                "rank_ic_tstat": e.rank_ic_tstat,
                "rank_ic_positive_ratio": e.rank_ic_positive_ratio,
                "turnover_mean": e.turnover_mean,
                "long_short_spread_annualized": e.long_short_spread_annualized,
                "distribution_stats": e.distribution_stats,
                "quantile_returns": e.quantile_returns,
                "ic_series": e.ic_series,
                "split_stability": e.split_stability,
                "leakage_audit": e.leakage_audit,
                "created_at": e.created_at.isoformat(),
            }
            for e in evals
        ],
    }


@router.post("/factors/{factor_id}/evaluate")
def evaluate_factor_endpoint(
    factor_id: str,
    req: FactorEvaluateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    e = evaluate_factor(
        db=db,
        factor_id_or_name=factor_id,
        dataset_id=req.dataset_id,
        horizon_days=req.horizon_days,
        quantiles=req.quantiles,
        start_date=req.start_date,
        end_date=req.end_date,
    )
    f = db.get(FactorDefinition, e.factor_id)
    return {
        "evaluation_id": e.evaluation_id,
        "factor_id": e.factor_id,
        "factor_name": f.factor_name if f else factor_id,
        "display_name": f.display_name if f else factor_id,
        "dataset_id": e.dataset_id,
        "horizon_days": e.horizon_days,
        "start_date": e.start_date.isoformat(),
        "end_date": e.end_date.isoformat(),
        "sample_count": e.sample_count,
        "date_count": e.date_count,
        "missing_rate": e.missing_rate,
        "ic_mean": e.ic_mean,
        "ic_std": e.ic_std,
        "ic_ir": e.ic_ir,
        "ic_tstat": e.ic_tstat,
        "ic_positive_ratio": e.ic_positive_ratio,
        "rank_ic_mean": e.rank_ic_mean,
        "rank_ic_std": e.rank_ic_std,
        "rank_ic_ir": e.rank_ic_ir,
        "rank_ic_tstat": e.rank_ic_tstat,
        "rank_ic_positive_ratio": e.rank_ic_positive_ratio,
        "turnover_mean": e.turnover_mean,
        "long_short_spread_annualized": e.long_short_spread_annualized,
        "distribution_stats": e.distribution_stats,
        "quantile_returns": e.quantile_returns,
        "ic_series": e.ic_series,
        "split_stability": e.split_stability,
        "leakage_audit": e.leakage_audit,
    }


@router.get("/factors/correlation")
def get_factor_correlations(dataset_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    return compute_factor_correlation_matrix(db=db, dataset_id=dataset_id)


@router.get("/experiments")
def list_experiments(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(Experiment).order_by(desc(Experiment.created_at))).all()
    return {
        "count": len(rows),
        "experiments": [_serialize_experiment(e) for e in rows],
    }


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    e = db.get(Experiment, experiment_id)
    if e is None:
        raise AquilaError("EXPERIMENT_NOT_FOUND", f"Experiment '{experiment_id}' not found.", status_code=404)
    return _serialize_experiment(e)


def _serialize_experiment(e: Experiment) -> dict[str, Any]:
    return {
        "experiment_id": e.experiment_id,
        "dataset_id": e.dataset_id,
        "name": e.name,
        "engine": e.engine,
        "model_type": e.model_type,
        "features": e.features,
        "parameters": e.parameters,
        "label_spec": e.label_spec,
        "train_range": [e.train_start.isoformat(), e.train_end.isoformat()],
        "valid_range": [e.valid_start.isoformat(), e.valid_end.isoformat()],
        "test_range": [e.test_start.isoformat(), e.test_end.isoformat()],
        "purge_days": e.purge_days,
        "embargo_days": e.embargo_days,
        "random_seed": e.random_seed,
        "code_commit": e.code_commit,
        "environment_lock_hash": e.environment_lock_hash,
        "metrics": e.metrics,
        "feature_importance": e.feature_importance,
        "predictions_uri": e.predictions_uri,
        "artifact_uri": e.artifact_uri,
        "error_log": e.error_log,
        "status": e.status,
        "created_at": e.created_at.isoformat(),
    }


@router.post("/experiments")
def create_experiment_endpoint(req: ExperimentCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    payload = req.model_dump(mode="json")

    def _runner(ctx: JobContext, p: dict[str, Any]) -> dict[str, Any]:
        ctx.update_progress(20)
        with get_session_factory()() as worker_db:
            exp = run_model_experiment(
                db=worker_db,
                dataset_id=p["dataset_id"],
                name=p["name"],
                model_type=p["model_type"],
                features=p["features"],
                train_start=date.fromisoformat(p["train_start"]),
                train_end=date.fromisoformat(p["train_end"]),
                valid_start=date.fromisoformat(p["valid_start"]),
                valid_end=date.fromisoformat(p["valid_end"]),
                test_start=date.fromisoformat(p["test_start"]),
                test_end=date.fromisoformat(p["test_end"]),
                horizon_days=int(p["horizon_days"]),
                purge_days=int(p["purge_days"]),
                embargo_days=int(p["embargo_days"]),
                parameters=p.get("parameters"),
                engine=p["engine"],
                random_seed=int(p["random_seed"]),
            )
            ctx.update_progress(95)
            return {"experiment_id": exp.experiment_id, "artifact_uri": exp.artifact_uri}

    job = job_manager.submit(
        db=db,
        job_type="MODEL_EXPERIMENT",
        payload=payload,
        runner=_runner,
        idempotency_key=req.idempotency_key,
        run_inline=not req.run_async,
    )
    if job.status == "FAILED":
        raise AquilaError(job.error_code or "EXPERIMENT_FAILED", job.error_message or "Experiment failed.", status_code=400)
    exp_id = (job.result_json or {}).get("experiment_id")
    exp_obj = db.get(Experiment, exp_id) if exp_id else None
    return {
        "job": serialize_job(job),
        "experiment": _serialize_experiment(exp_obj) if exp_obj else None,
    }


@router.get("/strategies")
def list_strategies(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(Strategy)).all()
    return {
        "strategies": [
            {
                "strategy_id": s.strategy_id,
                "name": s.name,
                "description": s.description,
                "config": s.config,
                "code_version": s.code_version,
            }
            for s in rows
        ]
    }


@router.get("/backtests")
def list_backtests(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(BacktestRun).order_by(desc(BacktestRun.created_at))).all()
    return {
        "count": len(rows),
        "backtests": [
            {
                "backtest_id": b.backtest_id,
                "name": b.name,
                "dataset_id": b.dataset_id,
                "experiment_id": b.experiment_id,
                "factor_id": b.factor_id,
                "benchmark_symbol": b.benchmark_symbol,
                "start_date": b.start_date.isoformat(),
                "end_date": b.end_date.isoformat(),
                "rebalance_frequency": b.rebalance_frequency,
                "execution_rule": b.execution_rule,
                "commission_bps": float(b.commission_bps),
                "slippage_bps": float(b.slippage_bps),
                "top_k": b.top_k,
                "status": b.status,
                "metrics": (b.summary_json or {}).get("metrics", {}),
                "survivorship_bias_note": b.survivorship_bias_note,
                "created_at": b.created_at.isoformat(),
            }
            for b in rows
        ],
    }


@router.get("/backtests/{backtest_id}")
def get_backtest_detail(backtest_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    b = db.get(BacktestRun, backtest_id)
    if b is None:
        raise AquilaError("BACKTEST_NOT_FOUND", f"Backtest '{backtest_id}' not found.", status_code=404)
    daily = db.scalars(
        select(DailyReturn)
        .where(DailyReturn.backtest_id == b.backtest_id)
        .order_by(DailyReturn.trade_date.asc())
    ).all()
    fills = db.scalars(
        select(SimulatedFill)
        .where(SimulatedFill.backtest_id == b.backtest_id)
        .order_by(desc(SimulatedFill.trade_date))
        .limit(200)
    ).all()
    metrics_rows = db.scalars(
        select(BacktestMetric).where(BacktestMetric.backtest_id == b.backtest_id)
    ).all()
    return {
        "backtest_id": b.backtest_id,
        "name": b.name,
        "dataset_id": b.dataset_id,
        "experiment_id": b.experiment_id,
        "factor_id": b.factor_id,
        "strategy_id": b.strategy_id,
        "benchmark_symbol": b.benchmark_symbol,
        "start_date": b.start_date.isoformat(),
        "end_date": b.end_date.isoformat(),
        "initial_cash": float(b.initial_cash),
        "top_k": b.top_k,
        "commission_bps": float(b.commission_bps),
        "slippage_bps": float(b.slippage_bps),
        "rebalance_frequency": b.rebalance_frequency,
        "execution_rule": b.execution_rule,
        "corporate_action_policy": b.corporate_action_policy,
        "survivorship_bias_note": b.survivorship_bias_note,
        "code_commit": b.code_commit,
        "engine_version": b.engine_version,
        "status": b.status,
        "artifact_uri": b.artifact_uri,
        "metrics": {m.metric_name: m.metric_value for m in metrics_rows} or (b.summary_json or {}).get("metrics", {}),
        "monthly_returns": (b.summary_json or {}).get("monthly_returns", []),
        "annual_returns": (b.summary_json or {}).get("annual_returns", []),
        "daily_series": [
            {
                "date": d.trade_date.isoformat(),
                "net_return": d.net_return,
                "gross_return": d.gross_return,
                "benchmark_return": d.benchmark_return,
                "equity_value": d.equity_value,
                "benchmark_value": d.benchmark_value,
                "drawdown": d.drawdown,
                "turnover": d.turnover,
            }
            for d in daily
        ],
        "simulated_fills": [
            {
                "fill_id": f.fill_id,
                "signal_date": f.signal_date.isoformat() if f.signal_date else None,
                "trade_date": f.trade_date.isoformat(),
                "symbol": f.symbol,
                "side": f.side,
                "quantity": round(float(f.quantity), 4),
                "fill_price": round(float(f.fill_price), 4),
                "commission": round(float(f.commission), 4),
                "slippage": round(float(f.slippage), 4),
                "execution_rule": f.execution_rule,
                "simulation": True,
            }
            for f in fills
        ],
    }


@router.post("/backtests")
def create_backtest_endpoint(req: BacktestCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    payload = req.model_dump(mode="json")

    def _runner(ctx: JobContext, p: dict[str, Any]) -> dict[str, Any]:
        ctx.update_progress(25)
        with get_session_factory()() as worker_db:
            bt = run_backtest(
                db=worker_db,
                dataset_id=p["dataset_id"],
                strategy_id=p.get("strategy_id"),
                experiment_id=p.get("experiment_id"),
                factor_id=p.get("factor_id"),
                name=p["name"],
                benchmark_symbol=p["benchmark_symbol"],
                start_date=date.fromisoformat(p["start_date"]) if p.get("start_date") else None,
                end_date=date.fromisoformat(p["end_date"]) if p.get("end_date") else None,
                initial_cash=float(p["initial_cash"]),
                top_k=int(p["top_k"]),
                commission_bps=float(p["commission_bps"]),
                slippage_bps=float(p["slippage_bps"]),
                rebalance_frequency=p["rebalance_frequency"],
                execution_rule=p["execution_rule"],
            )
            return {"backtest_id": bt.backtest_id, "artifact_uri": bt.artifact_uri}

    job = job_manager.submit(
        db=db,
        job_type="BACKTEST",
        payload=payload,
        runner=_runner,
        idempotency_key=req.idempotency_key,
        run_inline=not req.run_async,
    )
    if job.status == "FAILED":
        raise AquilaError(job.error_code or "BACKTEST_FAILED", job.error_message or "Backtest failed.", status_code=400)
    bt_id = (job.result_json or {}).get("backtest_id")
    return {
        "job": serialize_job(job),
        "backtest": get_backtest_detail(bt_id, db) if bt_id else None,
    }


# ============================================================================
# 6. Simulated Portfolios (Simulation = TRUE Only, Zero Broker Trading)
# ============================================================================


@router.get("/portfolios")
def list_portfolios(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(Portfolio).order_by(Portfolio.created_at.asc())).all()
    return {
        "simulation_only": True,
        "portfolios": [rebuild_portfolio_ledger(db, p.portfolio_id) for p in rows],
    }


@router.post("/portfolios")
def create_portfolio(req: PortfolioCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    p = Portfolio(
        name=req.name,
        description=req.description,
        initial_cash=Decimal(f"{req.initial_cash:.2f}"),
        base_currency=req.base_currency.upper()[:3],
        status="ACTIVE",
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return rebuild_portfolio_ledger(db, p.portfolio_id)


@router.get("/portfolios/{portfolio_id}")
def get_portfolio(portfolio_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    return rebuild_portfolio_ledger(db, portfolio_id)


@router.post("/portfolios/{portfolio_id}/transactions")
def add_portfolio_transaction(
    portfolio_id: str,
    req: PortfolioTransactionRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    record_simulated_transaction(
        db=db,
        portfolio_id=portfolio_id,
        transaction_type=req.transaction_type,
        trade_date=req.trade_date,
        symbol=req.symbol,
        quantity=req.quantity,
        price=req.price,
        fees=req.fees,
        cash_amount=req.cash_amount,
        split_ratio=req.split_ratio,
        note=req.note,
    )
    return rebuild_portfolio_ledger(db, portfolio_id)


@router.get("/portfolios/{portfolio_id}/export/gnucash", response_class=PlainTextResponse)
def export_portfolio_gnucash_csv(portfolio_id: str, db: Session = Depends(get_db)) -> PlainTextResponse:
    state = rebuild_portfolio_ledger(db, portfolio_id)
    csv_data = export_portfolio_to_gnucash_csv(state)
    return PlainTextResponse(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="aquila_sim_{portfolio_id[:8]}_gnucash.csv"'},
    )


# ============================================================================
# 7. AI Research, Evidence Ledger, Reports & Obsidian Export
# ============================================================================


@router.get("/ai/config")
def get_ai_config_endpoint() -> dict[str, Any]:
    return get_public_ai_status()


@router.post("/ai/config")
def update_ai_config_endpoint(req: AiConfigUpdateRequest) -> dict[str, Any]:
    try:
        return save_local_ai_config(
            provider=req.provider,
            model=req.model,
            api_key=req.api_key,
            api_base=req.api_base,
            clear_key=req.clear_key,
        )
    except ValueError as exc:
        raise AquilaError("INVALID_AI_CONFIG", str(exc), status_code=400)


@router.post("/ai/test")
def test_ai_connection_endpoint(req: AiConnectionTestRequest) -> dict[str, Any]:
    saved = resolve_ai_config()
    provider = (req.provider or saved.provider or "gemini").strip().lower()
    if provider == "local_deterministic":
        return {
            "ok": True,
            "provider": "local_deterministic",
            "model": "evidence-synth-1.0",
            "latency_ms": 0,
            "reply_excerpt": "Offline deterministic rule synthesizer ready.",
        }

    key = (
        req.api_key.strip()
        if (req.api_key and req.api_key.strip() and "••••" not in req.api_key)
        else saved.api_key
    )
    model = (req.model or saved.model or "gemini-4-hydrogen").strip()

    try:
        if provider == "gemini":
            if not key:
                raise AquilaError(
                    "GEMINI_KEY_MISSING",
                    "Please enter a Google Gemini API Key (from Google AI Studio) or set GEMINI_API_KEY in .env.",
                    status_code=400,
                )
            base = (req.api_base or saved.api_base or "https://generativelanguage.googleapis.com/v1beta").strip()
            return GeminiAdapter(api_key=key, model=model, api_base=base).test_connection()

        if provider == "openai_compatible":
            base = (req.api_base or saved.api_base).strip()
            if not base or not key:
                raise AquilaError(
                    "OPENAI_CONFIG_MISSING",
                    "OpenAI-compatible mode requires both API Base URL and API Key.",
                    status_code=400,
                )
            return OpenAICompatibleAdapter(api_key=key, api_base=base, model=model).test_connection()

        raise AquilaError("UNSUPPORTED_AI_PROVIDER", f"Unsupported provider '{provider}'.", status_code=400)
    except AquilaError:
        raise
    except Exception as exc:
        raise AquilaError(
            "AI_CONNECTION_TEST_FAILED",
            str(exc),
            status_code=502,
            details={"provider": provider, "model": model},
        )


@router.get("/research/tools")
def list_ai_tools() -> dict[str, Any]:
    return {
        "policy": "READ_ONLY_BY_DEFAULT_NO_TRADING_NO_RAW_SQL",
        "tools": READ_ONLY_TOOL_SCHEMAS,
    }


@router.get("/research/runs")
def list_research_runs(db: Session = Depends(get_db)) -> dict[str, Any]:
    runs = db.scalars(select(AgentRun).order_by(desc(AgentRun.started_at)).limit(30)).all()
    return {
        "runs": [
            {
                "agent_run_id": r.agent_run_id,
                "task_type": r.task_type,
                "question": r.question,
                "subject_id": r.subject_id,
                "as_of_date": r.as_of_date.isoformat() if r.as_of_date else None,
                "workflow_engine": r.workflow_engine,
                "model_provider": r.model_provider,
                "status": r.status,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "error_summary": r.error_summary,
            }
            for r in runs
        ]
    }


@router.get("/research/runs/{run_id}")
def get_research_run(run_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    r = db.get(AgentRun, run_id)
    if r is None:
        raise AquilaError("RESEARCH_RUN_NOT_FOUND", f"Research run '{run_id}' not found.", status_code=404)
    calls = db.scalars(
        select(ToolCallLog).where(ToolCallLog.agent_run_id == run_id).order_by(ToolCallLog.called_at.asc())
    ).all()
    rep = db.scalar(select(ResearchReport).where(ResearchReport.agent_run_id == run_id))
    return {
        "agent_run_id": r.agent_run_id,
        "question": r.question,
        "subject_id": r.subject_id,
        "as_of_date": r.as_of_date.isoformat() if r.as_of_date else None,
        "workflow_engine": r.workflow_engine,
        "status": r.status,
        "report_id": rep.report_id if rep else None,
        "tool_calls": [
            {
                "tool_call_id": c.tool_call_id,
                "tool_name": c.tool_name,
                "arguments_summary": c.arguments_summary,
                "result_summary": c.result_summary,
                "status": c.status,
                "duration_ms": c.duration_ms,
                "called_at": c.called_at.isoformat(),
            }
            for c in calls
        ],
    }


@router.post("/research/runs")
def create_research_run_endpoint(req: ResearchRunRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    payload = req.model_dump(mode="json")

    def _runner(ctx: JobContext, p: dict[str, Any]) -> dict[str, Any]:
        ctx.update_progress(20)
        with get_session_factory()() as worker_db:
            res = execute_ai_research_run(
                db=worker_db,
                question=p["question"],
                symbol=p["symbol"],
                as_of_date=date.fromisoformat(p["as_of_date"]) if p.get("as_of_date") else None,
                workflow_engine=p["workflow_engine"],
            )
            return res

    job = job_manager.submit(
        db=db,
        job_type="AI_RESEARCH",
        payload=payload,
        runner=_runner,
        idempotency_key=req.idempotency_key,
        run_inline=not req.run_async,
    )
    if job.status == "FAILED":
        raise AquilaError(job.error_code or "AI_RESEARCH_FAILED", job.error_message or "AI research failed.", status_code=400)
    rep_id = (job.result_json or {}).get("report_id")
    return {
        "job": serialize_job(job),
        "report": get_report_detail(rep_id, db) if rep_id else None,
    }


@router.get("/reports")
def list_reports(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(ResearchReport).order_by(desc(ResearchReport.created_at))).all()
    return {
        "count": len(rows),
        "reports": [
            {
                "report_id": r.report_id,
                "agent_run_id": r.agent_run_id,
                "title": r.title,
                "report_type": r.report_type,
                "subject_symbol": r.subject_symbol,
                "as_of_date": r.as_of_date.isoformat() if r.as_of_date else None,
                "status": r.status,
                "obsidian_path": r.obsidian_path,
                "created_at": r.created_at.isoformat(),
                "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
            }
            for r in rows
        ],
    }


@router.get("/reports/{report_id}")
def get_report_detail(report_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    r = db.get(ResearchReport, report_id)
    if r is None:
        raise AquilaError("REPORT_NOT_FOUND", f"Report '{report_id}' not found.", status_code=404)
    evs = db.scalars(
        select(ResearchEvidence).where(ResearchEvidence.report_id == report_id)
    ).all()
    calls: list[ToolCallLog] = []
    if r.agent_run_id:
        calls = db.scalars(
            select(ToolCallLog)
            .where(ToolCallLog.agent_run_id == r.agent_run_id)
            .order_by(ToolCallLog.called_at.asc())
        ).all()
    return {
        "report_id": r.report_id,
        "agent_run_id": r.agent_run_id,
        "title": r.title,
        "report_type": r.report_type,
        "subject_symbol": r.subject_symbol,
        "as_of_date": r.as_of_date.isoformat() if r.as_of_date else None,
        "status": r.status,
        "structured_payload": r.structured_payload,
        "markdown_content": r.markdown_content,
        "markdown_uri": r.markdown_uri,
        "obsidian_path": r.obsidian_path,
        "created_at": r.created_at.isoformat(),
        "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        "evidence": [
            {
                "evidence_id": e.evidence_id,
                "claim_id": e.claim_id,
                "claim_category": e.claim_category,
                "claim_text": e.claim_text,
                "source_type": e.source_type,
                "source_url": e.source_url,
                "source_document_id": e.source_document_id,
                "dataset_id": e.dataset_id,
                "query_parameters": e.query_parameters,
                "content_hash": e.content_hash,
                "verification_status": e.verification_status,
            }
            for e in evs
        ],
        "tool_calls": [
            {
                "tool_name": c.tool_name,
                "arguments_summary": c.arguments_summary,
                "result_summary": c.result_summary,
                "status": c.status,
                "duration_ms": c.duration_ms,
            }
            for c in calls
        ],
    }


@router.post("/reports/{report_id}/review")
def review_report(report_id: str, req: ReportReviewRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    r = db.get(ResearchReport, report_id)
    if r is None:
        raise AquilaError("REPORT_NOT_FOUND", f"Report '{report_id}' not found.", status_code=404)
    st = req.status.strip().upper()
    if st not in {"DRAFT", "APPROVED", "ARCHIVED"}:
        raise AquilaError("INVALID_REPORT_STATUS", f"Invalid report status '{st}'.", status_code=400)
    r.status = st
    r.reviewed_at = datetime.now(timezone.utc)
    if isinstance(r.structured_payload, dict):
        r.structured_payload = {**r.structured_payload, "review_status": st}
    db.commit()
    return get_report_detail(report_id, db)


@router.post("/reports/{report_id}/export-obsidian")
def export_report_obsidian_endpoint(
    report_id: str,
    req: ObsidianExportRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    r = db.get(ResearchReport, report_id)
    if r is None:
        raise AquilaError("REPORT_NOT_FOUND", f"Report '{report_id}' not found.", status_code=404)
    cfg = get_settings()
    fname = req.filename or f"{r.subject_symbol or 'AQUILA'}_{r.as_of_date or 'brief'}_{r.report_id[:8]}.md"
    try:
        out_path = export_markdown_to_obsidian(
            vault_path=cfg.obsidian_vault_path,
            filename=fname,
            markdown_content=r.markdown_content,
            subfolder=req.subfolder,
            overwrite=req.overwrite,
        )
    except FileExistsError as exc:
        raise AquilaError("OBSIDIAN_NOTE_EXISTS", str(exc), status_code=409)
    except FileNotFoundError as exc:
        raise AquilaError("OBSIDIAN_VAULT_NOT_FOUND", str(exc), status_code=404)

    r.obsidian_path = str(out_path)
    db.commit()
    return {"report_id": r.report_id, "obsidian_path": str(out_path), "overwritten": req.overwrite}


@router.get("/knowledge/search")
def search_knowledge_endpoint(q: str = Query(..., min_length=1), top_k: int = 5) -> dict[str, Any]:
    cfg = get_settings()
    return search_obsidian_knowledge_base(
        query=q,
        vault_path=cfg.obsidian_vault_path,
        knowledge_python_exe=cfg.knowledge_os_python_exe,
        top_k=top_k,
    )


# ============================================================================
# 8. Data Center, Quality Checks & Unified Background Jobs
# ============================================================================


@router.get("/data/overview")
def get_data_center_overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = get_settings()
    sources = db.scalars(select(DataSourceRecord).order_by(DataSourceRecord.code.asc())).all()
    ingestions = db.scalars(select(IngestionRun).order_by(desc(IngestionRun.started_at)).limit(30)).all()
    checks = db.scalars(select(QualityCheck).order_by(desc(QualityCheck.checked_at)).limit(40)).all()
    datasets = db.scalars(select(Dataset).order_by(desc(Dataset.created_at)).limit(20)).all()
    return {
        "storage_paths": {
            "data_root": str(cfg.resolved_data_root),
            "obsidian_vault_path": cfg.obsidian_vault_path,
        },
        "sources": [
            {
                "code": s.code,
                "name": s.name,
                "category": s.category,
                "base_url": s.base_url,
                "delay_policy": s.delay_policy,
                "license_note": s.license_note,
                "status": s.status,
                "last_success_at": s.last_success_at.isoformat() if s.last_success_at else None,
            }
            for s in sources
        ],
        "ingestions": [
            {
                "ingestion_id": i.ingestion_id,
                "job_id": i.job_id,
                "source_code": i.source_code,
                "scope": i.scope,
                "symbols": i.symbols_json,
                "status": i.status,
                "rows_written": i.rows_written,
                "bronze_uri": i.bronze_uri,
                "silver_uri": i.silver_uri,
                "error_summary": i.error_summary,
                "started_at": i.started_at.isoformat() if i.started_at else None,
                "finished_at": i.finished_at.isoformat() if i.finished_at else None,
            }
            for i in ingestions
        ],
        "quality_checks": [
            {
                "check_id": c.check_id,
                "ingestion_id": c.ingestion_id,
                "dataset_id": c.dataset_id,
                "check_name": c.check_name,
                "severity": c.severity,
                "status": c.status,
                "checked_rows": c.checked_rows,
                "failed_rows": c.failed_rows,
                "details": c.details_json,
                "checked_at": c.checked_at.isoformat(),
            }
            for c in checks
        ],
        "datasets": [
            {
                "dataset_id": d.dataset_id,
                "name": d.name,
                "version": d.version,
                "row_count": d.row_count,
                "security_count": d.security_count,
                "date_start": d.date_start.isoformat() if d.date_start else None,
                "date_end": d.date_end.isoformat() if d.date_end else None,
                "content_hash": d.content_hash,
                "storage_uri": d.storage_uri,
            }
            for d in datasets
        ],
    }


@router.post("/data/ingestions")
def create_ingestion_job(req: IngestionCreateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    payload = req.model_dump(mode="json")

    def _runner(ctx: JobContext, p: dict[str, Any]) -> dict[str, Any]:
        src = str(p["source"]).lower()
        syms: list[str] = p.get("symbols") or []
        summary: dict[str, Any] = {}
        with get_session_factory()() as worker_db:
            if src in ("sec_edgar", "all"):
                ctx.update_progress(15)
                sec_out = []
                for s in syms:
                    sec_obj = resolve_security(worker_db, s)
                    if sec_obj.asset_type == "COMMON_STOCK" and sec_obj.cik:
                        sec_out.append(ingest_sec_for_symbol(worker_db, s, job_id=ctx.job_id))
                summary["sec_edgar"] = sec_out

            if src in ("fred_alfred", "all"):
                ctx.update_progress(45)
                summary["fred_alfred"] = ingest_fred_macro(
                    worker_db,
                    series_ids=p.get("macro_series"),
                    job_id=ctx.job_id,
                )

            if src in ("market_bars", "yahoo_chart_eod", "all") and syms:
                ctx.update_progress(70)
                summary["market_bars"] = ingest_market_bars(
                    worker_db,
                    symbols=syms,
                    start_date=date.fromisoformat(p["start_date"]),
                    job_id=ctx.job_id,
                )

            if p.get("build_dataset_name") and syms and src in ("market_bars", "yahoo_chart_eod", "all"):
                ctx.update_progress(90)
                ds = build_research_dataset(
                    worker_db,
                    name=str(p["build_dataset_name"]),
                    symbols=syms,
                )
                summary["dataset"] = {"dataset_id": ds.dataset_id, "version": ds.version}
        return summary

    job = job_manager.submit(
        db=db,
        job_type="DATA_INGESTION",
        payload=payload,
        runner=_runner,
        idempotency_key=req.idempotency_key,
        run_inline=not req.run_async,
    )
    if job.status == "FAILED":
        raise AquilaError(job.error_code or "INGESTION_FAILED", job.error_message or "Ingestion failed.", status_code=502)
    return serialize_job(job)


@router.get("/jobs")
def list_jobs(limit: int = Query(default=30, ge=1, le=200), db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(Job).order_by(desc(Job.created_at)).limit(limit)).all()
    return {"jobs": [serialize_job(j) for j in rows]}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    j = db.get(Job, job_id)
    if j is None:
        raise AquilaError("JOB_NOT_FOUND", f"Job '{job_id}' not found.", status_code=404)
    return serialize_job(j)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    j = job_manager.request_cancel(db, job_id)
    return serialize_job(j)
