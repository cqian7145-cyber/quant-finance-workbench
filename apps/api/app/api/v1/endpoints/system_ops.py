from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from datetime import date, datetime, timezone
import json
from typing import Any
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.deps import get_active_settings, us_market_session_info
from app.api.v1.schemas import IngestionCreateRequest
from app.core.errors import AquilaError
from app.core.security import LOCAL_SESSION_TOKEN
from app.db.session import db_runtime, get_db, get_session_factory
from app.models.entities import (
    BacktestRun,
    DailyBar,
    DataSourceRecord,
    Dataset,
    Experiment,
    Filing,
    FilingSection,
    FinancialFact,
    IngestionRun,
    Job,
    MacroObservation,
    QualityCheck,
    ResearchReport,
    Security,
    WatchlistItem,
)
from app.services.ai_config_store import get_public_ai_status
from app.services.data_pipeline import (
    build_research_dataset,
    ingest_fred_macro,
    ingest_market_bars,
    ingest_sec_for_symbol,
    resolve_security,
)
from app.services.integration_hub import probe_all_integrations
from app.services.job_manager import JobContext, job_manager, serialize_job

router = APIRouter()


@router.get("/health")
def get_health(db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = get_active_settings()
    sec_count = db.scalar(select(func.count()).select_from(Security)) or 0
    bar_count = db.scalar(select(func.count()).select_from(DailyBar)) or 0
    fact_count = db.scalar(select(func.count()).select_from(FinancialFact)) or 0
    sec_text_count = db.scalar(select(func.count()).select_from(FilingSection)) or 0
    ds_count = db.scalar(select(func.count()).select_from(Dataset)) or 0
    return {
        "status": "ok",
        "product": "AQUILA",
        "version": "1.3.0",
        "session_token": LOCAL_SESSION_TOKEN,
        "market_session": us_market_session_info(),
        "database": {
            "dialect": db_runtime.dialect_name,
            "wal_enabled": db_runtime.dialect_name == "sqlite",
            "fallback_active": db_runtime.fallback_active,
            "fallback_reason": db_runtime.fallback_reason,
        },
        "ai_engine": get_public_ai_status(cfg),
        "counts": {
            "securities": sec_count,
            "daily_bars": bar_count,
            "financial_facts": fact_count,
            "filing_sections": sec_text_count,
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

    watchlist_rows = list(db.scalars(select(WatchlistItem).order_by(WatchlistItem.created_at.asc())).all())
    wl_sec_ids = [w.security_id for w in watchlist_rows]
    sec_by_id = {
        s.security_id: s
        for s in (db.scalars(select(Security).where(Security.security_id.in_(wl_sec_ids))).all() if wl_sec_ids else [])
    }
    bars_by_sec: dict[str, list[DailyBar]] = {}
    if wl_sec_ids:
        for b in db.scalars(
            select(DailyBar)
            .where(DailyBar.security_id.in_(wl_sec_ids))
            .order_by(DailyBar.security_id.asc(), desc(DailyBar.trade_date))
        ).all():
            bl = bars_by_sec.setdefault(b.security_id, [])
            if len(bl) < 2:
                bl.append(b)

    watchlist_cards: list[dict[str, Any]] = []
    for w in watchlist_rows:
        sec = sec_by_id.get(w.security_id)
        if not sec:
            continue
        bars = bars_by_sec.get(sec.security_id, [])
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
        "market_session": us_market_session_info(),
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


@router.get("/data/overview")
def get_data_center_overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = get_active_settings()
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
    cfg = get_active_settings()

    def _runner(ctx: JobContext, p: dict[str, Any]) -> dict[str, Any]:
        src = str(p["source"]).lower()
        syms: list[str] = p.get("symbols") or []
        summary: dict[str, Any] = {}
        with get_session_factory()() as worker_db:
            if src in ("sec_edgar", "all"):
                ctx.update_progress(15, stage="Syncing SEC EDGAR filings, XBRL facts & 10-K/10-Q sections")
                sec_out = []
                for s in syms:
                    ctx.check_cancelled()
                    sec_obj = resolve_security(worker_db, s)
                    if sec_obj.asset_type == "COMMON_STOCK" and sec_obj.cik:
                        sec_out.append(
                            ingest_sec_for_symbol(worker_db, s, settings=cfg, job_id=ctx.job_id)
                        )
                summary["sec_edgar"] = sec_out

            if src in ("fred_alfred", "all"):
                ctx.update_progress(45, stage="Syncing FRED / ALFRED macroeconomic series")
                summary["fred_alfred"] = ingest_fred_macro(
                    worker_db,
                    series_ids=p.get("macro_series"),
                    settings=cfg,
                    job_id=ctx.job_id,
                )

            if src in ("market_bars", "yahoo_chart_eod", "all") and syms:
                ctx.update_progress(70, stage="Syncing split/dividend-aligned daily OHLCV bars")
                summary["market_bars"] = ingest_market_bars(
                    worker_db,
                    symbols=syms,
                    start_date=date.fromisoformat(p["start_date"]),
                    settings=cfg,
                    job_id=ctx.job_id,
                )

            if p.get("build_dataset_name") and syms and src in ("market_bars", "yahoo_chart_eod", "all"):
                ctx.update_progress(90, stage="Materializing cell-hashed Gold research dataset")
                ds = build_research_dataset(
                    worker_db,
                    name=str(p["build_dataset_name"]),
                    symbols=syms,
                    settings=cfg,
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


@router.get("/jobs/{job_id}/events")
async def stream_job_events(job_id: str) -> StreamingResponse:
    """Server-Sent Events (SSE) real-time job progress stream for non-blocking background jobs."""
    factory = get_session_factory()
    with factory() as db:
        if db.get(Job, job_id) is None:
            raise AquilaError("JOB_NOT_FOUND", f"Job '{job_id}' not found.", status_code=404)

    async def _event_gen() -> AsyncGenerator[str, None]:
        terminal = {"SUCCEEDED", "FAILED", "CANCELLED"}
        for _ in range(600):  # Up to 5 minutes at 0.5s intervals
            with factory() as poll_db:
                j = poll_db.get(Job, job_id)
                if j is None:
                    break
                snap = serialize_job(j)
            yield f"data: {json.dumps(snap)}\n\n"
            if snap["status"] in terminal:
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(_event_gen(), media_type="text/event-stream")


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    j = job_manager.request_cancel(db, job_id)
    return serialize_job(j)
