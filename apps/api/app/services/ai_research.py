from __future__ import annotations

import hashlib
import re
import time
from datetime import date, datetime, time as dtime, timezone
from typing import Any
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from adapters.fred.vintage import filter_macro_point_in_time
from adapters.knowledge_rag.obsidian_rag import search_obsidian_knowledge_base
from adapters.llm.gemini_client import GeminiAdapter, OpenAICompatibleAdapter
from adapters.sec.companyfacts import compute_pit_ttm_flow
from adapters.tradingagents.runner import run_tradingagents_cli
from app.core.config import Settings, get_settings
from app.core.errors import AquilaError
from app.core.security import redact_secrets
from app.models.entities import (
    AgentRun,
    BacktestRun,
    DailyBar,
    Dataset,
    Experiment,
    FactorEvaluation,
    Filing,
    FilingSection,
    FinancialFact,
    MacroObservation,
    ResearchEvidence,
    ResearchReport,
    Security,
    ToolCallLog,
)
from app.services.ai_config_store import resolve_ai_config
from app.services.data_pipeline import resolve_security


# Audited Read-Only Research Tool Schemas (12 active tools, zero raw SQL, zero broker trading)
READ_ONLY_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {"name": "search_securities", "write_access": False, "parameters": ["query"]},
    {"name": "get_company_profile", "write_access": False, "parameters": ["security_id"]},
    {"name": "get_sec_filings", "write_access": False, "parameters": ["security_id", "form_type", "as_of_date"]},
    {"name": "get_filing_sections", "write_access": False, "parameters": ["security_id", "section_code", "as_of_date"]},
    {"name": "get_financial_facts", "write_access": False, "parameters": ["security_id", "concepts", "as_of_date"]},
    {"name": "get_macro_series", "write_access": False, "parameters": ["series_id", "as_of_date"]},
    {"name": "get_price_bars", "write_access": False, "parameters": ["security_id", "as_of_date", "limit"]},
    {"name": "get_factor_report", "write_access": False, "parameters": ["factor_id"]},
    {"name": "get_experiment_result", "write_access": False, "parameters": ["experiment_id"]},
    {"name": "get_backtest_report", "write_access": False, "parameters": ["backtest_id", "symbol", "as_of_date"]},
    {"name": "search_research_notes", "write_access": False, "parameters": ["query", "as_of_date"]},
    {"name": "save_report_draft", "write_access": "DRAFT_ONLY", "parameters": ["title", "summary"]},
]

# Gemini REST v1beta `functionDeclarations` for true L3 dynamic multi-company / quant tool planning
GEMINI_READ_ONLY_FUNCTION_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "search_securities",
        "description": "Search registered US stocks and ETFs by ticker symbol or company name.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"query": {"type": "STRING", "description": "Ticker or company name substring"}},
            "required": ["query"],
        },
    },
    {
        "name": "get_company_profile",
        "description": "Retrieve canonical company profile, CIK, exchange, and GICS sector.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"security_id": {"type": "STRING", "description": "Ticker symbol (e.g. AAPL, GOOGL) or UUID"}},
            "required": ["security_id"],
        },
    },
    {
        "name": "get_sec_filings",
        "description": "Retrieve official SEC EDGAR filing index (10-K, 10-Q, 8-K) disclosed on or before as_of_date.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "security_id": {"type": "STRING"},
                "form_type": {"type": "STRING", "description": "Optional form filter such as 10-K or 10-Q"},
            },
            "required": ["security_id"],
        },
    },
    {
        "name": "get_filing_sections",
        "description": "Retrieve SEC 10-K/10-Q Item 1A (Risk Factors) and Item 7/2 (MD&A) text excerpts disclosed on or before as_of_date.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "security_id": {"type": "STRING"},
                "section_code": {"type": "STRING", "description": "Optional: ITEM_1A_RISK, ITEM_7_MDA, or ITEM_2_MDA"},
            },
            "required": ["security_id"],
        },
    },
    {
        "name": "get_financial_facts",
        "description": "Retrieve Point-in-Time SEC XBRL fundamental facts (revenue, net_income, operating_cash_flow, stockholders_equity, etc.) visible as of the PIT cutoff.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "security_id": {"type": "STRING"},
                "concepts": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Canonical metrics e.g. ['revenue', 'net_income', 'operating_cash_flow']",
                },
            },
            "required": ["security_id"],
        },
    },
    {
        "name": "get_macro_series",
        "description": "Retrieve Point-in-Time FRED/ALFRED macroeconomic observations (DFF, DGS10, DGS2, UNRATE, CPIAUCSL, VIXCLS).",
        "parameters": {
            "type": "OBJECT",
            "properties": {"series_id": {"type": "STRING", "description": "FRED series ID such as DGS10 or CPIAUCSL"}},
            "required": ["series_id"],
        },
    },
    {
        "name": "get_price_bars",
        "description": "Retrieve historical split/dividend-adjusted daily OHLCV bars up to the PIT cutoff date.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "security_id": {"type": "STRING"},
                "limit": {"type": "INTEGER", "description": "Number of trailing sessions (default 65)"},
            },
            "required": ["security_id"],
        },
    },
    {
        "name": "get_factor_report",
        "description": "Retrieve cross-sectional IC, Rank IC, Newey-West HAC t-stat, and quantile spread evaluations from Factor Lab.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"factor_id": {"type": "STRING", "description": "Optional factor name e.g. momentum_20d or roe_pit"}},
        },
    },
    {
        "name": "get_experiment_result",
        "description": "Retrieve out-of-sample Qlib LightGBM / Ridge model experiment metrics and feature importances.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"experiment_id": {"type": "STRING", "description": "Optional experiment UUID"}},
        },
    },
    {
        "name": "get_backtest_report",
        "description": "Retrieve cost-aware next_open historical backtest performance metrics matching a symbol universe.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"symbol": {"type": "STRING", "description": "Optional ticker symbol filter"}},
        },
    },
    {
        "name": "search_research_notes",
        "description": "Search local Obsidian knowledge base notes filtered to notes written on or before the PIT cutoff date.",
        "parameters": {
            "type": "OBJECT",
            "properties": {"query": {"type": "STRING"}},
            "required": ["query"],
        },
    },
]

FORBIDDEN_TOOL_NAMES = {
    "place_order",
    "cancel_order",
    "modify_order",
    "transfer_funds",
    "execute_raw_sql",
    "delete_experiment",
    "overwrite_daily_bars",
}

CLAIM_TAG_REGEX = re.compile(r"\[(CLAIM-[A-Z0-9\-]+)\]")


def verify_and_sanitize_llm_citations(
    synthesis: dict[str, Any],
    valid_claim_ids: set[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Deterministic post-LLM Citation & Claim Integrity Verifier:
    - Scans `summary`, `hypotheses`, `bull_case`, `bear_case`, `risks`, `unknowns` for `[CLAIM-*]` references.
    - Strips any fabricated/hallucinated `[CLAIM-*]` tag that does NOT exist in `ai.research_evidence` (`valid_claim_ids`)!
    - Produces an explicit `citation_audit` record attached to the structured report payload.
    """
    cleaned_out: dict[str, Any] = dict(synthesis)
    verified_cited: set[str] = set()
    hallucinated_removed: set[str] = set()

    def _scrub_text(txt: str) -> str:
        def _repl(match: re.Match[str]) -> str:
            cid = match.group(1)
            if cid in valid_claim_ids:
                verified_cited.add(cid)
                return f"[{cid}]"
            hallucinated_removed.add(cid)
            return "[UNVERIFIED-CITATION-REMOVED]"

        cleaned = CLAIM_TAG_REGEX.sub(_repl, txt)
        return re.sub(r"\s*\[UNVERIFIED-CITATION-REMOVED\]", "", cleaned).strip()

    if isinstance(cleaned_out.get("summary"), str):
        cleaned_out["summary"] = _scrub_text(cleaned_out["summary"])

    for list_key in ("hypotheses", "bull_case", "bear_case", "risks", "unknowns"):
        raw_val = cleaned_out.get(list_key)
        if isinstance(raw_val, list):
            cleaned_out[list_key] = [_scrub_text(str(item)) for item in raw_val if str(item).strip()]

    audit = {
        "verifier_version": "2.0.0",
        "registered_claim_count": len(valid_claim_ids),
        "verified_claims_cited": sorted(verified_cited),
        "hallucinated_claims_stripped": sorted(hallucinated_removed),
        "integrity_passed": len(hallucinated_removed) == 0,
    }
    return cleaned_out, audit


def _coerce_date(val: date | str | None, default_dt: date) -> date:
    if isinstance(val, date):
        return val
    if isinstance(val, str) and val.strip():
        try:
            return date.fromisoformat(val.strip()[:10])
        except ValueError:
            return default_dt
    return default_dt


class ReadOnlyResearchToolbox:
    """Audited read-only tool executor for AI Research Director (logs every call to `ai.tool_calls`)."""

    def __init__(
        self,
        db: Session,
        agent_run_id: str,
        default_as_of_date: date | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.db = db
        self.agent_run_id = agent_run_id
        self.default_as_of_date = default_as_of_date or datetime.now(timezone.utc).date()
        self.cfg = settings or get_settings()

    def invoke(self, tool_name: str, **kwargs: Any) -> Any:
        if tool_name in FORBIDDEN_TOOL_NAMES:
            raise AquilaError(
                code="AI_PERMISSION_DENIED",
                message=f"Tool '{tool_name}' violates AQUILA read-only AI boundary.",
                status_code=403,
            )
        fn = getattr(self, f"_tool_{tool_name}", None)
        if fn is None:
            raise AquilaError("UNKNOWN_AI_TOOL", f"Tool '{tool_name}' is not registered.", status_code=400)

        t0 = time.perf_counter()
        status = "SUCCEEDED"
        summary: dict[str, Any] = {}
        try:
            res = fn(**kwargs)
            if isinstance(res, list):
                summary = {"count": len(res)}
            elif isinstance(res, dict):
                summary = {"keys": list(res.keys())[:10]}
            return res
        except Exception as exc:
            status = "FAILED"
            summary = {"error": str(exc)[:300]}
            raise
        finally:
            dur_ms = int((time.perf_counter() - t0) * 1000)
            self.db.add(
                ToolCallLog(
                    agent_run_id=self.agent_run_id,
                    tool_name=tool_name,
                    arguments_summary=redact_secrets({k: str(v)[:120] for k, v in kwargs.items()}),
                    result_summary=summary,
                    status=status,
                    duration_ms=dur_ms,
                )
            )
            self.db.flush()

    def execute_llm_function_call(self, fn_name: str, fn_args: dict[str, Any]) -> Any:
        """Safe adapter enforcing `self.default_as_of_date` ceiling on every Gemini functionCall!"""
        safe_args = dict(fn_args or {})
        # Prevent LLM from bypassing the run's PIT `as_of_date` ceiling!
        if fn_name in {
            "get_sec_filings",
            "get_filing_sections",
            "get_financial_facts",
            "get_macro_series",
            "get_price_bars",
            "get_backtest_report",
            "search_research_notes",
        }:
            req_dt = _coerce_date(safe_args.get("as_of_date"), self.default_as_of_date)
            safe_args["as_of_date"] = min(req_dt, self.default_as_of_date)
        return self.invoke(fn_name, **safe_args)

    def _tool_search_securities(self, query: str) -> list[dict[str, Any]]:
        q = f"%{query.strip().upper()}%"
        rows = self.db.scalars(
            select(Security)
            .where(or_(Security.canonical_symbol.ilike(q), Security.company_name.ilike(q)))
            .limit(10)
        ).all()
        return [
            {
                "security_id": r.security_id,
                "symbol": r.canonical_symbol,
                "company_name": r.company_name,
                "cik": r.cik,
                "sector": r.sector,
            }
            for r in rows
        ]

    def _tool_get_company_profile(self, security_id: str) -> dict[str, Any]:
        sec = resolve_security(self.db, security_id)
        return {
            "security_id": sec.security_id,
            "symbol": sec.canonical_symbol,
            "company_name": sec.company_name,
            "cik": sec.cik,
            "exchange_code": sec.exchange_code,
            "asset_type": sec.asset_type,
            "sector": sec.sector,
            "industry": sec.industry,
            "currency": sec.currency,
        }

    def _tool_get_sec_filings(
        self,
        security_id: str,
        form_type: str | None = None,
        as_of_date: date | str | None = None,
    ) -> list[dict[str, Any]]:
        sec = resolve_security(self.db, security_id)
        cutoff = _coerce_date(as_of_date, self.default_as_of_date)
        stmt = select(Filing).where(Filing.security_id == sec.security_id, Filing.filing_date <= cutoff)
        if form_type:
            stmt = stmt.where(Filing.form_type == form_type.upper())
        rows = self.db.scalars(stmt.order_by(desc(Filing.filing_date)).limit(12)).all()
        return [
            {
                "filing_id": f.filing_id,
                "accession_no": f.accession_no,
                "form_type": f.form_type,
                "filing_date": f.filing_date.isoformat() if f.filing_date else None,
                "report_date": f.report_date.isoformat() if f.report_date else None,
                "accepted_at": f.accepted_at.isoformat() if f.accepted_at else None,
                "filing_url": f.filing_url,
            }
            for f in rows
        ]

    def _tool_get_filing_sections(
        self,
        security_id: str,
        section_code: str | None = None,
        as_of_date: date | str | None = None,
    ) -> list[dict[str, Any]]:
        sec = resolve_security(self.db, security_id)
        cutoff_dt = _coerce_date(as_of_date, self.default_as_of_date)
        cutoff_ts = datetime.combine(cutoff_dt, dtime(23, 59, 59), tzinfo=timezone.utc)
        stmt = select(FilingSection).where(
            FilingSection.security_id == sec.security_id,
            FilingSection.available_at <= cutoff_ts,
        )
        if section_code:
            stmt = stmt.where(FilingSection.section_code == section_code.upper())
        rows = self.db.scalars(
            stmt.order_by(desc(FilingSection.available_at), FilingSection.chunk_index.asc()).limit(6)
        ).all()
        return [
            {
                "section_id": r.section_id,
                "accession_no": r.accession_no,
                "form_type": r.form_type,
                "section_code": r.section_code,
                "section_title": r.section_title,
                "chunk_index": r.chunk_index,
                "report_date": r.report_date.isoformat() if r.report_date else None,
                "available_at": r.available_at.isoformat(),
                "excerpt": r.text_content[:1600],
                "source_url": r.source_url,
                "content_hash": r.content_hash,
            }
            for r in rows
        ]

    def _tool_get_financial_facts(
        self,
        security_id: str,
        concepts: list[str] | None = None,
        as_of_date: date | str | None = None,
    ) -> list[dict[str, Any]]:
        sec = resolve_security(self.db, security_id)
        cutoff_dt = _coerce_date(as_of_date, self.default_as_of_date)
        cutoff_ts = datetime.combine(cutoff_dt, dtime(23, 59, 59), tzinfo=timezone.utc)

        stmt = select(FinancialFact).where(
            FinancialFact.security_id == sec.security_id,
            FinancialFact.available_at <= cutoff_ts,
        )
        if concepts:
            stmt = stmt.where(FinancialFact.canonical_metric.in_(concepts))
        rows = self.db.scalars(stmt.order_by(desc(FinancialFact.period_end)).limit(60)).all()
        return [
            {
                "fact_id": r.fact_id,
                "concept": r.concept,
                "canonical_metric": r.canonical_metric,
                "statement_type": r.statement_type,
                "period_kind": (r.dimensions or {}).get("period_kind"),
                "unit": r.unit,
                "value": float(r.value),
                "period_start": r.period_start.isoformat() if r.period_start else None,
                "period_end": r.period_end.isoformat(),
                "filed_at": r.filed_at.isoformat() if r.filed_at else None,
                "available_at": r.available_at.isoformat(),
                "accession_no": r.accession_no,
                "source_url": r.source_url,
                "content_hash": r.content_hash,
            }
            for r in rows
        ]

    def _tool_get_macro_series(self, series_id: str, as_of_date: date | str | None = None) -> list[dict[str, Any]]:
        cutoff = _coerce_date(as_of_date, self.default_as_of_date)
        rows = self.db.scalars(
            select(MacroObservation)
            .where(MacroObservation.series_id == series_id.upper())
            .order_by(MacroObservation.observation_date.asc())
        ).all()
        obs_dicts = [
            {
                "series_id": r.series_id,
                "series_title": r.series_title,
                "observation_date": r.observation_date,
                "value": float(r.value) if r.value is not None else None,
                "unit": r.unit,
                "vintage_date": r.vintage_date,
                "source_url": r.source_url,
            }
            for r in rows
        ]
        pit = filter_macro_point_in_time(obs_dicts, cutoff)[-12:]
        return [
            {
                **p,
                "observation_date": p["observation_date"].isoformat(),
                "vintage_date": p["vintage_date"].isoformat(),
            }
            for p in pit
        ]

    def _tool_get_price_bars(
        self,
        security_id: str,
        as_of_date: date | str | None = None,
        limit: int = 65,
    ) -> list[dict[str, Any]]:
        sec = resolve_security(self.db, security_id)
        cutoff = _coerce_date(as_of_date, self.default_as_of_date)
        stmt = select(DailyBar).where(
            DailyBar.security_id == sec.security_id,
            DailyBar.trade_date <= cutoff,
        )
        safe_lim = max(5, min(500, int(limit or 65)))
        rows = self.db.scalars(stmt.order_by(desc(DailyBar.trade_date)).limit(safe_lim)).all()
        return [
            {
                "trade_date": b.trade_date.isoformat(),
                "open": float(b.open_raw or 0.0),
                "high": float(b.high_raw or 0.0),
                "low": float(b.low_raw or 0.0),
                "close": float(b.close_raw or 0.0),
                "adjusted_close": float(b.adjusted_close or b.close_raw or 0.0),
                "volume": int(b.volume or 0),
                "adjustment_method": b.adjustment_method,
                "source_name": b.source_name,
            }
            for b in reversed(rows)
        ]

    def _tool_get_factor_report(self, factor_id: str | None = None) -> list[dict[str, Any]]:
        stmt = select(FactorEvaluation).order_by(desc(FactorEvaluation.created_at)).limit(5)
        if factor_id:
            stmt = stmt.where(FactorEvaluation.factor_id == factor_id)
        rows = self.db.scalars(stmt).all()
        return [
            {
                "evaluation_id": r.evaluation_id,
                "factor_id": r.factor_id,
                "dataset_id": r.dataset_id,
                "ic_mean": r.ic_mean,
                "rank_ic_mean": r.rank_ic_mean,
                "rank_ic_hac_tstat": r.rank_ic_tstat,
                "sample_count": r.sample_count,
            }
            for r in rows
        ]

    def _tool_get_experiment_result(self, experiment_id: str | None = None) -> list[dict[str, Any]]:
        stmt = select(Experiment).where(Experiment.status == "SUCCEEDED").order_by(desc(Experiment.created_at)).limit(3)
        if experiment_id:
            stmt = select(Experiment).where(Experiment.experiment_id == experiment_id)
        rows = self.db.scalars(stmt).all()
        return [
            {
                "experiment_id": e.experiment_id,
                "name": e.name,
                "engine": e.engine,
                "model_type": e.model_type,
                "metrics": e.metrics,
            }
            for e in rows
        ]

    def _tool_get_backtest_report(
        self,
        backtest_id: str | None = None,
        symbol: str | None = None,
        as_of_date: date | str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Filters backtests strictly by `end_date <= cutoff` and (when `symbol` is provided) verifies
        that `symbol` actually belongs to the backtest dataset's universe so unrelated strategies are never misattributed!
        """
        cutoff = _coerce_date(as_of_date, self.default_as_of_date)
        stmt = (
            select(BacktestRun)
            .where(BacktestRun.status == "SUCCEEDED", BacktestRun.end_date <= cutoff)
            .order_by(desc(BacktestRun.created_at))
            .limit(8)
        )
        if backtest_id:
            stmt = select(BacktestRun).where(BacktestRun.backtest_id == backtest_id)
        rows = self.db.scalars(stmt).all()
        sym_upper = symbol.strip().upper() if symbol else None
        out: list[dict[str, Any]] = []
        for b in rows:
            if sym_upper:
                ds = self.db.get(Dataset, b.dataset_id)
                manifest_syms = [s.upper() for s in ((ds.source_manifest or {}).get("symbols") or [])] if ds else []
                if manifest_syms and sym_upper not in manifest_syms:
                    continue
            out.append(
                {
                    "backtest_id": b.backtest_id,
                    "name": b.name,
                    "dataset_id": b.dataset_id,
                    "start_date": b.start_date.isoformat(),
                    "end_date": b.end_date.isoformat(),
                    "execution_rule": b.execution_rule,
                    "corporate_action_policy": b.corporate_action_policy,
                    "metrics": (b.summary_json or {}).get("metrics", {}),
                }
            )
            if len(out) >= 3:
                break
        return out

    def _tool_search_research_notes(
        self,
        query: str,
        as_of_date: date | str | None = None,
    ) -> dict[str, Any]:
        cutoff = _coerce_date(as_of_date, self.default_as_of_date)
        return search_obsidian_knowledge_base(
            query=query,
            vault_path=self.cfg.obsidian_vault_path,
            knowledge_python_exe=self.cfg.knowledge_os_python_exe,
            top_k=4,
            as_of_date=cutoff,
        )

    def _tool_save_report_draft(self, title: str, summary: str) -> dict[str, Any]:
        return {"status": "DRAFT_STAGED", "title": title[:160], "summary_chars": len(summary)}


def execute_ai_research_run(
    db: Session,
    question: str,
    symbol: str = "MSFT",
    as_of_date: date | None = None,
    workflow_engine: str = "research_director",
    settings: Settings | None = None,
    job_ctx: Any = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    ai_cfg = resolve_ai_config(cfg)
    eff_date = as_of_date or datetime.now(timezone.utc).date()
    cutoff_ts = datetime.combine(eff_date, dtime(23, 59, 59), tzinfo=timezone.utc)
    sec = resolve_security(db, symbol)

    agent_run = AgentRun(
        task_type="EQUITY_RESEARCH_BRIEF",
        question=question,
        subject_type="SECURITY",
        subject_id=sec.canonical_symbol,
        as_of_date=eff_date,
        workflow_engine=workflow_engine,
        model_provider=ai_cfg.provider if ai_cfg.is_llm_ready else "local_deterministic",
        model_name=ai_cfg.model if ai_cfg.is_llm_ready else "evidence-synth-2.0",
        prompt_version="2.0.0",
        status="RUNNING",
        started_at=datetime.now(timezone.utc),
    )
    db.add(agent_run)
    db.commit()
    db.refresh(agent_run)

    toolbox = ReadOnlyResearchToolbox(
        db=db,
        agent_run_id=agent_run.agent_run_id,
        default_as_of_date=eff_date,
        settings=cfg,
    )

    try:
        profile = toolbox.invoke("get_company_profile", security_id=sec.security_id)
        filings = toolbox.invoke("get_sec_filings", security_id=sec.security_id, as_of_date=eff_date)
        filing_sections = toolbox.invoke("get_filing_sections", security_id=sec.security_id, as_of_date=eff_date)
        facts_rows = toolbox.invoke(
            "get_financial_facts",
            security_id=sec.security_id,
            concepts=["revenue", "net_income", "operating_cash_flow", "stockholders_equity", "shares_outstanding"],
            as_of_date=eff_date,
        )
        bars = toolbox.invoke("get_price_bars", security_id=sec.security_id, as_of_date=eff_date, limit=65)
        fed_funds = toolbox.invoke("get_macro_series", series_id="DFF", as_of_date=eff_date)
        ust_10y = toolbox.invoke("get_macro_series", series_id="DGS10", as_of_date=eff_date)
        backtests = toolbox.invoke("get_backtest_report", symbol=sec.canonical_symbol, as_of_date=eff_date)
        notes = toolbox.invoke(
            "search_research_notes",
            query=f"{sec.canonical_symbol} {sec.company_name} valuation moat",
            as_of_date=eff_date,
        )

        report = ResearchReport(
            agent_run_id=agent_run.agent_run_id,
            title=f"{sec.canonical_symbol} ({sec.company_name}) — Evidence-Backed Research Brief",
            report_type="COMPANY_RESEARCH_BRIEF",
            subject_symbol=sec.canonical_symbol,
            as_of_date=eff_date,
            status="DRAFT",
        )
        db.add(report)
        db.flush()

        evidences: list[ResearchEvidence] = []
        facts_claims: list[dict[str, Any]] = []
        calc_claims: list[dict[str, Any]] = []
        unknowns: list[str] = []

        def _register_evidence(
            claim_id: str,
            category: str,
            text_val: str,
            source_type: str,
            source_url: str | None,
            doc_id: str | None = None,
            dataset_id: str | None = None,
            q_params: dict[str, Any] | None = None,
        ) -> str:
            digest = hashlib.sha256(f"{claim_id}|{text_val}|{source_url}".encode("utf-8")).hexdigest()[:32]
            ev = ResearchEvidence(
                report_id=report.report_id,
                claim_id=claim_id,
                claim_category=category,
                claim_text=text_val,
                source_type=source_type,
                source_url=source_url,
                source_document_id=doc_id,
                dataset_id=dataset_id,
                query_parameters=q_params or {},
                content_hash=digest,
                verification_status="VERIFIED",
            )
            db.add(ev)
            db.flush()
            evidences.append(ev)
            return ev.evidence_id

        # 1) SEC Filings Evidence
        if filings:
            f0 = filings[0]
            f_claim = (
                f"Latest SEC filing as of {eff_date.isoformat()} is Form {f0['form_type']} "
                f"(Accession {f0['accession_no']}, filed {f0['filing_date']})."
            )
            ev_id = _register_evidence(
                "CLAIM-SEC-FILING-01",
                "FACT",
                f_claim,
                "SEC_EDGAR_FILING",
                f0["filing_url"],
                doc_id=f0["accession_no"],
                q_params={"symbol": sec.canonical_symbol, "as_of_date": eff_date.isoformat()},
            )
            facts_claims.append(
                {"claim_id": "CLAIM-SEC-FILING-01", "text": f_claim, "evidence_id": ev_id, "source_url": f0["filing_url"]}
            )
        else:
            unknowns.append(f"No ingested SEC filings available for {sec.canonical_symbol} on or before {eff_date.isoformat()}.")

        # 1b) SEC 10-K / 10-Q Item 1A & MD&A Narrative Section Evidence
        for s_idx, sec_chunk in enumerate(filing_sections[:2], start=1):
            cid_txt = f"CLAIM-SEC-TEXT-{s_idx:02d}"
            snippet_clean = sec_chunk["excerpt"][:240].replace("\n", " ")
            s_claim = (
                f"{sec_chunk['form_type']} {sec_chunk['section_title']} (disclosed {sec_chunk['available_at'][:10]}): "
                f"\"{snippet_clean}...\""
            )
            ev_sid = _register_evidence(
                cid_txt,
                "FACT",
                s_claim,
                "SEC_FILING_NARRATIVE_SECTION",
                sec_chunk["source_url"],
                doc_id=f"{sec_chunk['accession_no']}#{sec_chunk['section_code']}",
                q_params={"section_code": sec_chunk["section_code"], "as_of_date": eff_date.isoformat()},
            )
            facts_claims.append(
                {"claim_id": cid_txt, "text": s_claim, "evidence_id": ev_sid, "source_url": sec_chunk["source_url"]}
            )

        # 2) SEC XBRL Financial Facts Evidence (using clean TTM for flow metrics & latest instant for balance sheet!)
        orm_facts = list(
            db.scalars(
                select(FinancialFact).where(
                    FinancialFact.security_id == sec.security_id,
                    FinancialFact.available_at <= cutoff_ts,
                    FinancialFact.canonical_metric.in_(
                        ["revenue", "net_income", "operating_cash_flow", "stockholders_equity"]
                    ),
                )
            ).all()
        )
        orm_by_m: dict[str, list[FinancialFact]] = {}
        for of in orm_facts:
            if of.canonical_metric:
                orm_by_m.setdefault(of.canonical_metric, []).append(of)
        for m_list in orm_by_m.values():
            m_list.sort(key=lambda x: (x.period_end, x.available_at))

        for idx, (m_key, label, is_flow) in enumerate(
            [
                ("revenue", "PIT TTM / Annual Revenue", True),
                ("net_income", "PIT TTM / Annual Net Income", True),
                ("operating_cash_flow", "PIT TTM / Annual Operating Cash Flow", True),
                ("stockholders_equity", "Latest Disclosed Stockholders' Equity", False),
            ],
            start=1,
        ):
            m_rows = orm_by_m.get(m_key) or []
            if m_rows:
                latest_f = m_rows[-1]
                cid = f"CLAIM-XBRL-{idx:02d}"
                if is_flow:
                    ttm_val, basis_tag = compute_pit_ttm_flow(m_rows, decision_ts=cutoff_ts)
                    disp_val = ttm_val if ttm_val is not None else float(latest_f.value)
                    basis_note = f"basis={basis_tag}, latest period ended {latest_f.period_end.isoformat()}"
                else:
                    disp_val = float(latest_f.value)
                    basis_note = f"as of period ended {latest_f.period_end.isoformat()}"
                val_b = disp_val / 1e9
                txt = (
                    f"{label}: ${val_b:,.2f}B ({latest_f.unit}, {basis_note}) "
                    f"[XBRL {latest_f.concept}, available_at {latest_f.available_at.isoformat()[:10]}]."
                )
                ev_id = _register_evidence(
                    cid,
                    "FACT",
                    txt,
                    "SEC_XBRL_COMPANYFACTS",
                    latest_f.source_url,
                    doc_id=latest_f.accession_no,
                    q_params={"concept": latest_f.concept, "as_of_date": eff_date.isoformat()},
                )
                facts_claims.append(
                    {"claim_id": cid, "text": txt, "evidence_id": ev_id, "source_url": latest_f.source_url}
                )
            else:
                unknowns.append(f"Missing PIT XBRL fact for '{label}' as of {eff_date.isoformat()}.")

        # 3) Price & Return Calculations
        if bars:
            last_b = bars[-1]
            first_b = bars[0]
            period_ret = ((last_b["adjusted_close"] / first_b["adjusted_close"]) - 1.0) if first_b["adjusted_close"] > 0 else 0.0
            calc_txt = (
                f"Closing price on {last_b['trade_date']} was ${last_b['close']:,.2f} USD "
                f"({last_b['adjustment_method']}, source: {last_b['source_name']}); "
                f"trailing {len(bars)}-session total-return adjusted performance = {period_ret * 100:.2f}%."
            )
            ev_px = _register_evidence(
                "CLAIM-CALC-PRICE-01",
                "CALCULATION",
                calc_txt,
                "MARKET_DAILY_BARS",
                None,
                doc_id=f"{sec.canonical_symbol}:{last_b['trade_date']}",
                q_params={"bars_window": len(bars), "as_of_date": eff_date.isoformat()},
            )
            calc_claims.append({"claim_id": "CLAIM-CALC-PRICE-01", "text": calc_txt, "evidence_id": ev_px})
        else:
            unknowns.append(f"No historical daily price bars ingested for {sec.canonical_symbol} as of {eff_date.isoformat()}.")

        # 4) Macro Environment Evidence
        if fed_funds and ust_10y:
            ff = fed_funds[-1]
            t10 = ust_10y[-1]
            macro_txt = (
                f"US Macro backdrop as of {eff_date.isoformat()}: Effective Fed Funds Rate (DFF) = {ff['value']}% "
                f"(obs {ff['observation_date']}, vintage {ff['vintage_date']}); "
                f"10Y Treasury Yield (DGS10) = {t10['value']}% (obs {t10['observation_date']})."
            )
            ev_m = _register_evidence(
                "CLAIM-MACRO-01",
                "FACT",
                macro_txt,
                "FRED_ALFRED_MACRO",
                t10["source_url"],
                doc_id="DFF+DGS10",
                q_params={"as_of_date": eff_date.isoformat()},
            )
            facts_claims.append(
                {"claim_id": "CLAIM-MACRO-01", "text": macro_txt, "evidence_id": ev_m, "source_url": t10["source_url"]}
            )

        # 5) Quant Backtest Context (strictly symbol-universe & PIT end_date matched!)
        if backtests:
            bt0 = backtests[0]
            btm = bt0["metrics"]
            bt_txt = (
                f"Universe-matched backtest '{bt0['name']}' ({bt0['execution_rule']}, {bt0['corporate_action_policy']}, "
                f"{bt0['start_date']}..{bt0['end_date']}) recorded cumulative return {btm.get('cumulative_return', 0) * 100:.2f}%, "
                f"Sharpe {btm.get('sharpe_ratio', 0):.2f}, Max Drawdown {btm.get('max_drawdown', 0) * 100:.2f}%."
            )
            ev_bt = _register_evidence(
                "CLAIM-QUANT-BT-01",
                "CALCULATION",
                bt_txt,
                "AQUILA_BACKTEST",
                None,
                dataset_id=bt0["dataset_id"],
                doc_id=bt0["backtest_id"],
            )
            calc_claims.append({"claim_id": "CLAIM-QUANT-BT-01", "text": bt_txt, "evidence_id": ev_bt})

        ta_supplement: str | None = None
        if workflow_engine == "tradingagents":
            ta_res = run_tradingagents_cli(
                cli_exe=cfg.tradingagents_cli_exe,
                symbol=sec.canonical_symbol,
                as_of_date=eff_date,
                output_dir=cfg.resolved_data_root / "artifacts" / "reports",
                job_ctx=job_ctx,
            )
            ta_supplement = ta_res["markdown_content"]

        valid_claim_ids = {fc["claim_id"] for fc in facts_claims}.union({cc["claim_id"] for cc in calc_claims})

        # L3 Agentic LLM Synthesis (Gemini with native functionDeclarations + strict responseSchema)
        llm_synthesis: dict[str, Any] | None = None
        llm_warning: str | None = None
        active_engine_label = "local_deterministic:evidence-synth-2.0"
        citation_audit: dict[str, Any] = {
            "verifier_version": "2.0.0",
            "registered_claim_count": len(valid_claim_ids),
            "verified_claims_cited": sorted(valid_claim_ids),
            "hallucinated_claims_stripped": [],
            "integrity_passed": True,
        }

        if ai_cfg.is_llm_ready:
            synth_tool_name = (
                "gemini_agentic_generate_content"
                if ai_cfg.provider == "gemini"
                else "openai_chat_completions"
            )
            t0 = time.perf_counter()
            try:
                if ai_cfg.provider == "gemini":
                    adapter: Any = GeminiAdapter(
                        api_key=ai_cfg.api_key,
                        model=ai_cfg.model,
                        api_base=ai_cfg.api_base,
                    )
                    raw_synth = adapter.synthesize_research_brief(
                        question=question,
                        company_profile=profile,
                        facts_claims=facts_claims,
                        calc_claims=calc_claims,
                        rag_snippets=notes.get("results", []),
                        as_of_date=eff_date.isoformat(),
                        filing_sections=filing_sections,
                        function_declarations=GEMINI_READ_ONLY_FUNCTION_DECLARATIONS,
                        tool_executor=toolbox.execute_llm_function_call,
                    )
                else:
                    adapter = OpenAICompatibleAdapter(
                        api_key=ai_cfg.api_key,
                        api_base=ai_cfg.api_base,
                        model=ai_cfg.model,
                    )
                    raw_synth = adapter.synthesize_research_brief(
                        question=question,
                        company_profile=profile,
                        facts_claims=facts_claims,
                        calc_claims=calc_claims,
                        rag_snippets=notes.get("results", []),
                        as_of_date=eff_date.isoformat(),
                        filing_sections=filing_sections,
                    )

                llm_synthesis, citation_audit = verify_and_sanitize_llm_citations(raw_synth, valid_claim_ids)
                active_engine_label = f"{ai_cfg.provider}:{ai_cfg.model}"
                db.add(
                    ToolCallLog(
                        agent_run_id=agent_run.agent_run_id,
                        tool_name=synth_tool_name,
                        arguments_summary={
                            "provider": ai_cfg.provider,
                            "model": ai_cfg.model,
                            "facts_count": len(facts_claims),
                            "calcs_count": len(calc_claims),
                            "sections_count": len(filing_sections),
                        },
                        result_summary={
                            "keys": list(llm_synthesis.keys()),
                            "citation_integrity_passed": citation_audit["integrity_passed"],
                        },
                        status="SUCCEEDED",
                        duration_ms=int((time.perf_counter() - t0) * 1000),
                    )
                )
                db.flush()
            except Exception as llm_exc:
                llm_warning = (
                    f"{ai_cfg.provider} ({ai_cfg.model}) synthesis error: {str(llm_exc)[:240]}. "
                    "Fell back to local deterministic evidence summary."
                )
                db.add(
                    ToolCallLog(
                        agent_run_id=agent_run.agent_run_id,
                        tool_name=synth_tool_name,
                        arguments_summary={"provider": ai_cfg.provider, "model": ai_cfg.model},
                        result_summary={"error": str(llm_exc)[:240]},
                        status="FAILED",
                        duration_ms=int((time.perf_counter() - t0) * 1000),
                    )
                )
                db.flush()

        def _as_str_list(val: Any, fallback: list[str]) -> list[str]:
            if isinstance(val, list):
                cleaned = [str(x).strip() for x in val if str(x).strip()]
                if cleaned:
                    return cleaned
            return fallback

        default_hypotheses = [
            f"{sec.company_name} ({sec.sector or 'US Equity'}) capital efficiency and TTM cash-flow conversion remain primary drivers of medium-term multiple durability.",
            "Forward equity risk premium sensitivity depends on the 10Y Treasury real yield trajectory and quarterly earnings revision breadth.",
        ]
        default_bull = [
            "Sustained TTM operating cash flow generation supports reinvestment and balance-sheet resilience.",
            "Demonstrated competitive scale within its core industry vertical.",
        ]
        default_bear = [
            "Multiple compression risk if 10Y Treasury yields rise or revenue growth decelerates versus consensus.",
            "Regulatory, capital expenditure intensity, or competitive margin pressure.",
        ]
        default_risks = [
            "Point-in-time accounting figures reflect historical SEC filings and may exclude subsequent non-GAAP segment adjustments.",
            "Historical price momentum and backtest Sharpe ratios do not predict future returns.",
        ]
        default_unknowns = unknowns or [
            "Forward management guidance text and unlisted competitor private metrics require manual transcript review."
        ]

        llm_unknowns = _as_str_list((llm_synthesis or {}).get("unknowns"), [])
        merged_unknowns = list(dict.fromkeys([*unknowns, *llm_unknowns])) or default_unknowns

        structured = {
            "title": report.title,
            "as_of_date": eff_date.isoformat(),
            "question": question,
            "ai_engine": active_engine_label,
            "llm_warning": llm_warning,
            "citation_audit": citation_audit,
            "company_profile": profile,
            "summary": (
                str(llm_synthesis.get("summary")).strip()
                if (llm_synthesis and llm_synthesis.get("summary"))
                else (
                    f"Point-in-time evidence brief for {sec.canonical_symbol} ({sec.company_name}) as of {eff_date.isoformat()}, "
                    f"synthesizing {len(facts_claims)} verified regulatory/macro facts and {len(calc_claims)} reproducible market calculations."
                )
            ),
            "facts": facts_claims,
            "calculations": calc_claims,
            "hypotheses": _as_str_list((llm_synthesis or {}).get("hypotheses"), default_hypotheses),
            "bull_case": _as_str_list((llm_synthesis or {}).get("bull_case"), default_bull),
            "bear_case": _as_str_list((llm_synthesis or {}).get("bear_case"), default_bear),
            "risks": _as_str_list((llm_synthesis or {}).get("risks"), default_risks),
            "unknowns": merged_unknowns,
            "filing_sections_used": len(filing_sections),
            "knowledge_base_hits": notes.get("results", []),
            "evidence_ids": [e.evidence_id for e in evidences],
            "limitations": [
                "Research & educational output only — NOT investment advice or a trading recommendation.",
                "All tools executed in read-only PIT-guarded mode; live order execution is disabled by system design.",
            ],
            "review_status": "DRAFT",
        }

        md_sections = [
            "---",
            f"title: \"{report.title}\"",
            f"symbol: {sec.canonical_symbol}",
            f"as_of_date: {eff_date.isoformat()}",
            "type: research",
            "status: DRAFT",
            "generator: AQUILA Research Director v2.0",
            "---",
            "",
            f"# {report.title}",
            "",
            f"> **Research Question:** {question}  ",
            f"> **As-of Date (PIT Cutoff):** `{eff_date.isoformat()}` · **Review Status:** `DRAFT` (Requires human approval before Obsidian archival)",
            "",
            "## 1. Executive Summary",
            structured["summary"],
            "",
            "## 2. Verified Facts (Regulatory XBRL, 10-K/10-Q Text & Official Macro Sources)",
        ]
        for fc in facts_claims:
            src_link = f" ([Source]({fc['source_url']}))" if fc.get("source_url") else ""
            md_sections.append(f"- **[{fc['claim_id']}]** {fc['text']} *(Evidence `{fc['evidence_id'][:8]}`)*{src_link}")
        if not facts_claims:
            md_sections.append("- *No ingested official facts available for this cutoff date.*")

        md_sections.extend(["", "## 3. Reproducible AQUILA Calculations"])
        for cc in calc_claims:
            md_sections.append(f"- **[{cc['claim_id']}]** {cc['text']} *(Evidence `{cc['evidence_id'][:8]}`)*")
        if not calc_claims:
            md_sections.append("- *No market/backtest calculations available.*")

        md_sections.extend(["", "## 4. Hypotheses, Bull/Bear Cases & Counter-Evidence"])
        md_sections.append("### Hypotheses")
        for h in structured["hypotheses"]:
            md_sections.append(f"- {h}")
        md_sections.append("### Bull Case")
        for b in structured["bull_case"]:
            md_sections.append(f"- {b}")
        md_sections.append("### Bear Case & Risks (Counter-Evidence)")
        for br in structured["bear_case"] + structured["risks"]:
            md_sections.append(f"- {br}")

        md_sections.extend(["", "## 5. Explicit Unknowns & Citation Integrity Audit"])
        md_sections.append(
            f"- **Citation Verifier:** `integrity_passed={citation_audit['integrity_passed']}` "
            f"(verified cited: `{len(citation_audit['verified_claims_cited'])}`, stripped unverified: `{len(citation_audit['hallucinated_claims_stripped'])}`)"
        )
        for u in structured["unknowns"] + structured["limitations"]:
            md_sections.append(f"- {u}")

        if ta_supplement:
            md_sections.extend(["", "## Appendix: TradingAgents CLI Output", "", ta_supplement])

        md_body = "\n".join(md_sections)
        md_file = cfg.resolved_data_root / "artifacts" / "reports" / f"report_{report.report_id}.md"
        md_file.parent.mkdir(parents=True, exist_ok=True)
        md_file.write_text(md_body, encoding="utf-8")

        report.structured_payload = structured
        report.markdown_content = md_body
        report.markdown_uri = str(md_file)

        agent_run.status = "SUCCEEDED"
        agent_run.finished_at = datetime.now(timezone.utc)
        agent_run.artifact_uri = str(md_file)
        db.commit()
        db.refresh(report)

        return {
            "agent_run_id": agent_run.agent_run_id,
            "report_id": report.report_id,
            "status": agent_run.status,
            "evidence_count": len(evidences),
            "citation_audit": citation_audit,
            "markdown_uri": str(md_file),
        }
    except Exception as exc:
        agent_run.status = "FAILED"
        agent_run.error_summary = str(exc)
        agent_run.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise
