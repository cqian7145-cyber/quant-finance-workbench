from __future__ import annotations

import hashlib
import json
import time
from datetime import date, datetime, time as dtime, timezone
from typing import Any
import httpx
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from adapters.fred.vintage import filter_macro_point_in_time
from adapters.knowledge_rag.obsidian_rag import search_obsidian_knowledge_base
from adapters.llm.gemini_client import GeminiAdapter, OpenAICompatibleAdapter
from adapters.tradingagents.runner import run_tradingagents_cli
from app.core.config import Settings, get_settings
from app.core.errors import AquilaError
from app.core.security import redact_secrets
from app.services.ai_config_store import resolve_ai_config
from app.models.entities import (
    AgentRun,
    BacktestRun,
    DailyBar,
    Experiment,
    FactorEvaluation,
    Filing,
    FinancialFact,
    MacroObservation,
    ResearchEvidence,
    ResearchReport,
    Security,
    ToolCallLog,
)
from app.services.data_pipeline import resolve_security


# First-batch Read-Only Research Tool Schemas (Section 10.2 & 10.4)
READ_ONLY_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {"name": "search_securities", "write_access": False, "parameters": ["query"]},
    {"name": "get_company_profile", "write_access": False, "parameters": ["security_id"]},
    {"name": "get_sec_filings", "write_access": False, "parameters": ["security_id", "form_type", "date_range"]},
    {"name": "get_financial_facts", "write_access": False, "parameters": ["security_id", "concepts", "as_of_date"]},
    {"name": "get_macro_series", "write_access": False, "parameters": ["series_id", "as_of_date"]},
    {"name": "get_price_bars", "write_access": False, "parameters": ["security_id", "start_date", "end_date", "adjustment"]},
    {"name": "get_factor_report", "write_access": False, "parameters": ["factor_id", "dataset_id"]},
    {"name": "get_experiment_result", "write_access": False, "parameters": ["experiment_id"]},
    {"name": "get_backtest_report", "write_access": False, "parameters": ["backtest_id"]},
    {"name": "search_research_notes", "write_access": False, "parameters": ["query"]},
    {"name": "save_report_draft", "write_access": "DRAFT_ONLY", "parameters": ["report_payload"]},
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


class ReadOnlyResearchToolbox:
    """Audited read-only tool executor for AI Research Director (logs every call to `ai.tool_calls`)."""

    def __init__(self, db: Session, agent_run_id: str, settings: Settings | None = None) -> None:
        self.db = db
        self.agent_run_id = agent_run_id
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
        as_of_date: date | None = None,
    ) -> list[dict[str, Any]]:
        sec = resolve_security(self.db, security_id)
        stmt = select(Filing).where(Filing.security_id == sec.security_id)
        if form_type:
            stmt = stmt.where(Filing.form_type == form_type)
        if as_of_date:
            stmt = stmt.where(Filing.filing_date <= as_of_date)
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

    def _tool_get_financial_facts(
        self,
        security_id: str,
        concepts: list[str] | None = None,
        as_of_date: date | None = None,
    ) -> list[dict[str, Any]]:
        sec = resolve_security(self.db, security_id)
        cutoff_dt = as_of_date or datetime.now(timezone.utc).date()
        cutoff_ts = datetime.combine(cutoff_dt, dtime(23, 59, 59), tzinfo=timezone.utc)

        stmt = select(FinancialFact).where(
            FinancialFact.security_id == sec.security_id,
            FinancialFact.available_at <= cutoff_ts,
        )
        if concepts:
            stmt = stmt.where(FinancialFact.canonical_metric.in_(concepts))
        rows = self.db.scalars(stmt.order_by(desc(FinancialFact.period_end)).limit(40)).all()
        return [
            {
                "fact_id": r.fact_id,
                "concept": r.concept,
                "canonical_metric": r.canonical_metric,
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

    def _tool_get_macro_series(self, series_id: str, as_of_date: date | None = None) -> list[dict[str, Any]]:
        cutoff = as_of_date or datetime.now(timezone.utc).date()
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
        as_of_date: date | None = None,
        limit: int = 65,
    ) -> list[dict[str, Any]]:
        sec = resolve_security(self.db, security_id)
        stmt = select(DailyBar).where(DailyBar.security_id == sec.security_id)
        if as_of_date:
            stmt = stmt.where(DailyBar.trade_date <= as_of_date)
        rows = self.db.scalars(stmt.order_by(desc(DailyBar.trade_date)).limit(limit)).all()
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

    def _tool_get_backtest_report(self, backtest_id: str | None = None) -> list[dict[str, Any]]:
        stmt = select(BacktestRun).where(BacktestRun.status == "SUCCEEDED").order_by(desc(BacktestRun.created_at)).limit(3)
        if backtest_id:
            stmt = select(BacktestRun).where(BacktestRun.backtest_id == backtest_id)
        rows = self.db.scalars(stmt).all()
        return [
            {
                "backtest_id": b.backtest_id,
                "name": b.name,
                "dataset_id": b.dataset_id,
                "execution_rule": b.execution_rule,
                "metrics": (b.summary_json or {}).get("metrics", {}),
            }
            for b in rows
        ]

    def _tool_search_research_notes(self, query: str) -> dict[str, Any]:
        return search_obsidian_knowledge_base(
            query=query,
            vault_path=self.cfg.obsidian_vault_path,
            knowledge_python_exe=self.cfg.knowledge_os_python_exe,
            top_k=4,
        )


def execute_ai_research_run(
    db: Session,
    question: str,
    symbol: str = "MSFT",
    as_of_date: date | None = None,
    workflow_engine: str = "research_director",
    settings: Settings | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    ai_cfg = resolve_ai_config(cfg)
    eff_date = as_of_date or datetime.now(timezone.utc).date()
    sec = resolve_security(db, symbol)

    agent_run = AgentRun(
        task_type="EQUITY_RESEARCH_BRIEF",
        question=question,
        subject_type="SECURITY",
        subject_id=sec.canonical_symbol,
        as_of_date=eff_date,
        workflow_engine=workflow_engine,
        model_provider=ai_cfg.provider if ai_cfg.is_llm_ready else "local_deterministic",
        model_name=ai_cfg.model if ai_cfg.is_llm_ready else "evidence-synth-1.0",
        prompt_version="1.1.0",
        status="RUNNING",
        started_at=datetime.now(timezone.utc),
    )
    db.add(agent_run)
    db.commit()
    db.refresh(agent_run)

    toolbox = ReadOnlyResearchToolbox(db=db, agent_run_id=agent_run.agent_run_id, settings=cfg)

    try:
        profile = toolbox.invoke("get_company_profile", security_id=sec.security_id)
        filings = toolbox.invoke("get_sec_filings", security_id=sec.security_id, as_of_date=eff_date)
        facts_rows = toolbox.invoke(
            "get_financial_facts",
            security_id=sec.security_id,
            concepts=["revenue", "net_income", "operating_cash_flow", "stockholders_equity", "shares_outstanding"],
            as_of_date=eff_date,
        )
        bars = toolbox.invoke("get_price_bars", security_id=sec.security_id, as_of_date=eff_date, limit=65)
        fed_funds = toolbox.invoke("get_macro_series", series_id="DFF", as_of_date=eff_date)
        ust_10y = toolbox.invoke("get_macro_series", series_id="DGS10", as_of_date=eff_date)
        backtests = toolbox.invoke("get_backtest_report")
        notes = toolbox.invoke("search_research_notes", query=f"{sec.canonical_symbol} {sec.company_name} valuation moat")

        # Create draft report shell first so evidence rows reference report_id via foreign key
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
            facts_claims.append({"claim_id": "CLAIM-SEC-FILING-01", "text": f_claim, "evidence_id": ev_id, "source_url": f0["filing_url"]})
        else:
            unknowns.append(f"No ingested SEC filings available for {sec.canonical_symbol} on or before {eff_date.isoformat()}.")

        # 2) SEC XBRL Financial Facts Evidence
        latest_by_metric: dict[str, dict[str, Any]] = {}
        for fr in facts_rows:
            m = fr["canonical_metric"]
            if m and m not in latest_by_metric:
                latest_by_metric[m] = fr

        for idx, (m_key, label) in enumerate(
            [
                ("revenue", "Reported Revenue"),
                ("net_income", "Reported Net Income"),
                ("operating_cash_flow", "Operating Cash Flow"),
                ("stockholders_equity", "Stockholders' Equity"),
            ],
            start=1,
        ):
            item = latest_by_metric.get(m_key)
            if item:
                cid = f"CLAIM-XBRL-{idx:02d}"
                val_b = item["value"] / 1e9
                txt = (
                    f"{label}: ${val_b:,.2f}B ({item['unit']}) for period ended {item['period_end']} "
                    f"[XBRL {item['concept']}, available_at {item['available_at'][:10]}]."
                )
                ev_id = _register_evidence(
                    cid,
                    "FACT",
                    txt,
                    "SEC_XBRL_COMPANYFACTS",
                    item["source_url"],
                    doc_id=item.get("accession_no"),
                    q_params={"concept": item["concept"], "as_of_date": eff_date.isoformat()},
                )
                facts_claims.append({"claim_id": cid, "text": txt, "evidence_id": ev_id, "source_url": item["source_url"]})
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
                f"trailing {len(bars)}-session adjusted return = {period_ret * 100:.2f}%."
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
            facts_claims.append({"claim_id": "CLAIM-MACRO-01", "text": macro_txt, "evidence_id": ev_m, "source_url": t10["source_url"]})

        # 5) Quant Backtest Context (if any run exists)
        if backtests:
            bt0 = backtests[0]
            btm = bt0["metrics"]
            bt_txt = (
                f"Latest workspace backtest '{bt0['name']}' ({bt0['execution_rule']}) recorded "
                f"cumulative return {btm.get('cumulative_return', 0) * 100:.2f}%, "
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
            )
            ta_supplement = ta_res["markdown_content"]

        # External LLM (Google Gemini or OpenAI-compatible) synthesis strictly grounded in verified claims
        llm_synthesis: dict[str, Any] | None = None
        llm_warning: str | None = None
        active_engine_label = "local_deterministic:evidence-synth-1.0"

        if ai_cfg.is_llm_ready:
            synth_tool_name = (
                "gemini_generate_content"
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
                else:
                    adapter = OpenAICompatibleAdapter(
                        api_key=ai_cfg.api_key,
                        api_base=ai_cfg.api_base,
                        model=ai_cfg.model,
                    )
                llm_synthesis = adapter.synthesize_research_brief(
                    question=question,
                    company_profile=profile,
                    facts_claims=facts_claims,
                    calc_claims=calc_claims,
                    rag_snippets=notes.get("results", []),
                    as_of_date=eff_date.isoformat(),
                )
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
                        },
                        result_summary={"keys": list(llm_synthesis.keys())},
                        status="SUCCEEDED",
                        duration_ms=int((time.perf_counter() - t0) * 1000),
                    )
                )
                db.flush()
            except Exception as llm_exc:
                llm_warning = f"{ai_cfg.provider} ({ai_cfg.model}) synthesis error: {str(llm_exc)[:240]}. Fell back to local deterministic evidence summary."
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
            f"{sec.company_name} ({sec.sector or 'US Equity'}) capital efficiency and cash-flow conversion remain primary drivers of medium-term multiple durability.",
            "Forward equity risk premium sensitivity depends on the 10Y Treasury real yield trajectory and quarterly earnings revision breadth.",
        ]
        default_bull = [
            "Sustained operating cash flow generation supports reinvestment and balance-sheet resilience.",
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
            "knowledge_base_hits": notes.get("results", []),
            "evidence_ids": [e.evidence_id for e in evidences],
            "limitations": [
                "Research & educational output only — NOT investment advice or a trading recommendation.",
                "All tools executed in read-only mode; live order execution is disabled by system design.",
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
            "generator: AQUILA Research Director",
            "---",
            "",
            f"# {report.title}",
            "",
            f"> **Research Question:** {question}  ",
            f"> **As-of Date (PIT Cutoff):** `{eff_date.isoformat()}` · **Review Status:** `DRAFT` (Requires human review before archival)",
            "",
            "## 1. Executive Summary",
            structured["summary"],
            "",
            "## 2. Verified Facts (Regulatory & Official Macro Sources)",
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

        md_sections.extend(["", "## 5. Explicit Unknowns & Data Limitations"])
        for u in structured["unknowns"] + structured["limitations"]:
            md_sections.append(f"- {u}")

        if ta_supplement:
            md_sections.extend(["", "## Appendix: TradingAgents CLI Output", "", ta_supplement])

        md_body = "\n".join(md_sections)
        md_file = cfg.resolved_data_root / "artifacts" / "reports" / f"report_{report.report_id}.md"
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
            "markdown_uri": str(md_file),
        }
    except Exception as exc:
        agent_run.status = "FAILED"
        agent_run.error_summary = str(exc)
        agent_run.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise
