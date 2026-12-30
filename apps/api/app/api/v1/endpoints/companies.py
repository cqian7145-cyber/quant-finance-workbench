from __future__ import annotations

from datetime import date, datetime, time as dtime, timezone
from typing import Any
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from adapters.sec.companyfacts import compute_pit_ttm_flow
from app.api.v1.schemas import CompanyNoteCreateRequest, WatchlistAddRequest
from app.db.session import get_db
from app.models.entities import (
    CompanyNote,
    Filing,
    FilingSection,
    FinancialFact,
    ResearchReport,
    Security,
    SymbolHistory,
    WatchlistItem,
)
from app.services.data_pipeline import resolve_security
from app.services.screener_service import compute_security_snapshot

router = APIRouter()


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
            "pe_ratio": "Split-Aligned Market Cap / PIT TTM Net Income (positive earnings only; USD)",
            "pb_ratio": "Split-Aligned Market Cap / Latest Disclosed PIT Stockholders' Equity (USD)",
            "roe": "PIT TTM Net Income / Positive PIT Stockholders' Equity",
            "revenue_growth_yoy": "Same-Duration (Q_SINGLE vs Q_SINGLE or FY_12M vs FY_12M) YoY Revenue Growth",
            "gross_margin": "PIT TTM Gross Profit / PIT TTM Revenue",
            "net_margin": "PIT TTM Net Income / PIT TTM Revenue",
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
    limit: int = Query(default=200, ge=10, le=1000),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sec = resolve_security(db, symbol)
    stmt = select(FinancialFact).where(FinancialFact.security_id == sec.security_id)
    cutoff_ts: datetime | None = None
    if as_of_date:
        cutoff_ts = datetime.combine(as_of_date, dtime(23, 59, 59), tzinfo=timezone.utc)
        stmt = stmt.where(FinancialFact.available_at <= cutoff_ts)
    if statement_type:
        stmt = stmt.where(FinancialFact.statement_type == statement_type.upper())

    facts = list(
        db.scalars(
            stmt.order_by(desc(FinancialFact.period_end), desc(FinancialFact.available_at)).limit(limit)
        ).all()
    )

    # Compute exact PIT TTM summary as of `as_of_date` so DCF sandbox respects historical PIT cutoffs too!
    by_metric: dict[str, list[FinancialFact]] = {}
    for f_obj in facts:
        if f_obj.canonical_metric:
            by_metric.setdefault(f_obj.canonical_metric, []).append(f_obj)
    ttm_ocf, ocf_basis = compute_pit_ttm_flow(by_metric.get("operating_cash_flow", []), decision_ts=cutoff_ts)
    ttm_capex, _ = compute_pit_ttm_flow(by_metric.get("capex", []), decision_ts=cutoff_ts)
    ttm_rev, _ = compute_pit_ttm_flow(by_metric.get("revenue", []), decision_ts=cutoff_ts)
    ttm_ni, _ = compute_pit_ttm_flow(by_metric.get("net_income", []), decision_ts=cutoff_ts)
    ttm_fcf = (ttm_ocf - abs(ttm_capex or 0.0)) if ttm_ocf is not None else None

    grouped: dict[str, list[dict[str, Any]]] = {
        "INCOME_STATEMENT": [],
        "BALANCE_SHEET": [],
        "CASH_FLOW": [],
        "SHARES": [],
    }
    for f in facts:
        dims = f.dimensions or {}
        row = {
            "fact_id": f.fact_id,
            "taxonomy": f.taxonomy,
            "concept": f.concept,
            "canonical_metric": f.canonical_metric,
            "period_kind": dims.get("period_kind"),
            "duration_days": dims.get("duration_days"),
            "unit": f.unit,
            "value": float(f.value),
            "period_start": f.period_start.isoformat() if f.period_start else None,
            "period_end": f.period_end.isoformat(),
            "fiscal_year": f.fiscal_year,
            "fiscal_period": f.fiscal_period,
            "filed_at": f.filed_at.isoformat() if f.filed_at else None,
            "available_at": f.available_at.isoformat(),
            "accession_no": f.accession_no,
            "form": dims.get("form"),
            "source_url": f.source_url,
        }
        grouped.setdefault(f.statement_type or "OTHER", []).append(row)

    return {
        "security_id": sec.security_id,
        "symbol": sec.canonical_symbol,
        "cik": sec.cik,
        "pit_cutoff": as_of_date.isoformat() if as_of_date else None,
        "total_facts": len(facts),
        "ttm_summary": {
            "ttm_revenue": round(ttm_rev, 2) if ttm_rev is not None else None,
            "ttm_net_income": round(ttm_ni, 2) if ttm_ni is not None else None,
            "ttm_operating_cash_flow": round(ttm_ocf, 2) if ttm_ocf is not None else None,
            "ttm_capex": round(abs(ttm_capex), 2) if ttm_capex is not None else None,
            "ttm_free_cash_flow": round(ttm_fcf, 2) if ttm_fcf is not None else None,
            "ttm_basis": ocf_basis,
        },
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


@router.get("/companies/{symbol}/sections")
def get_company_filing_sections(
    symbol: str,
    as_of_date: date | None = None,
    section_code: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sec = resolve_security(db, symbol)
    stmt = select(FilingSection).where(FilingSection.security_id == sec.security_id)
    if as_of_date:
        cutoff_ts = datetime.combine(as_of_date, dtime(23, 59, 59), tzinfo=timezone.utc)
        stmt = stmt.where(FilingSection.available_at <= cutoff_ts)
    if section_code:
        stmt = stmt.where(FilingSection.section_code == section_code.upper())
    rows = db.scalars(
        stmt.order_by(desc(FilingSection.available_at), FilingSection.chunk_index.asc()).limit(16)
    ).all()
    return {
        "security_id": sec.security_id,
        "symbol": sec.canonical_symbol,
        "count": len(rows),
        "sections": [
            {
                "section_id": r.section_id,
                "accession_no": r.accession_no,
                "form_type": r.form_type,
                "section_code": r.section_code,
                "section_title": r.section_title,
                "chunk_index": r.chunk_index,
                "report_date": r.report_date.isoformat() if r.report_date else None,
                "available_at": r.available_at.isoformat(),
                "text_content": r.text_content,
                "source_url": r.source_url,
            }
            for r in rows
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
