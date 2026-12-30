from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from adapters.knowledge_rag.obsidian_rag import (
    export_markdown_to_obsidian,
    search_obsidian_knowledge_base,
)
from adapters.llm.gemini_client import GeminiAdapter, OpenAICompatibleAdapter
from app.api.v1.endpoints.deps import get_active_settings
from app.api.v1.schemas import (
    AiConfigUpdateRequest,
    AiConnectionTestRequest,
    ObsidianExportRequest,
    ReportReviewRequest,
    ResearchRunRequest,
)
from app.core.errors import AquilaError
from app.core.security import validate_ai_api_base_safety
from app.db.session import get_db, get_session_factory
from app.models.entities import AgentRun, ResearchEvidence, ResearchReport, ToolCallLog
from app.services.ai_config_store import (
    get_public_ai_status,
    resolve_ai_config,
    save_local_ai_config,
)
from app.services.ai_research import READ_ONLY_TOOL_SCHEMAS, execute_ai_research_run
from app.services.job_manager import JobContext, job_manager, serialize_job

router = APIRouter()


@router.get("/ai/config")
def get_ai_config_endpoint() -> dict[str, Any]:
    return get_public_ai_status(get_active_settings())


@router.post("/ai/config")
def update_ai_config_endpoint(req: AiConfigUpdateRequest) -> dict[str, Any]:
    cfg = get_active_settings()
    try:
        return save_local_ai_config(
            provider=req.provider,
            model=req.model,
            api_key=req.api_key,
            api_base=req.api_base,
            clear_key=req.clear_key,
            settings=cfg,
        )
    except AquilaError:
        raise
    except ValueError as exc:
        raise AquilaError("INVALID_AI_CONFIG", str(exc), status_code=400)


@router.post("/ai/test")
def test_ai_connection_endpoint(req: AiConnectionTestRequest) -> dict[str, Any]:
    cfg = get_active_settings()
    saved = resolve_ai_config(cfg)
    provider = (req.provider or saved.provider or "gemini").strip().lower()
    if provider == "local_deterministic":
        return {
            "ok": True,
            "provider": "local_deterministic",
            "model": "evidence-synth-2.0",
            "latency_ms": 0,
            "reply_excerpt": "Offline deterministic rule synthesizer ready.",
        }

    explicit_key_given = bool(req.api_key and req.api_key.strip() and "••••" not in req.api_key)
    using_saved_secret = (not explicit_key_given) and bool(saved.api_key)
    key = req.api_key.strip() if (explicit_key_given and req.api_key) else saved.api_key
    model = (req.model or saved.model or "gemini-4-hydrogen").strip()

    try:
        if provider == "gemini":
            if not key:
                raise AquilaError(
                    "GEMINI_KEY_MISSING",
                    "Please enter a Google Gemini API Key (from Google AI Studio) or set GEMINI_API_KEY in .env.",
                    status_code=400,
                )
            safe_base = validate_ai_api_base_safety(
                provider="gemini",
                requested_base=req.api_base,
                saved_base=saved.api_base or "https://generativelanguage.googleapis.com/v1beta",
                using_saved_secret=using_saved_secret,
            )
            return GeminiAdapter(
                api_key=key,
                model=model,
                api_base=safe_base or "https://generativelanguage.googleapis.com/v1beta",
            ).test_connection()

        if provider == "openai_compatible":
            safe_base = validate_ai_api_base_safety(
                provider="openai_compatible",
                requested_base=req.api_base,
                saved_base=saved.api_base,
                using_saved_secret=using_saved_secret,
            )
            if not safe_base or not key:
                raise AquilaError(
                    "OPENAI_CONFIG_MISSING",
                    "OpenAI-compatible mode requires both API Base URL and API Key.",
                    status_code=400,
                )
            return OpenAICompatibleAdapter(api_key=key, api_base=safe_base, model=model).test_connection()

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
    cfg = get_active_settings()

    def _runner(ctx: JobContext, p: dict[str, Any]) -> dict[str, Any]:
        ctx.update_progress(20, stage="Executing read-only PIT regulatory, macro & market audit")
        with get_session_factory()() as worker_db:
            res = execute_ai_research_run(
                db=worker_db,
                question=p["question"],
                symbol=p["symbol"],
                as_of_date=date.fromisoformat(p["as_of_date"]) if p.get("as_of_date") else None,
                workflow_engine=p["workflow_engine"],
                settings=cfg,
                job_ctx=ctx,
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
def list_reports(
    symbol: str | None = Query(default=None, description="Optional ticker filter for Copilot active symbol sync"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(ResearchReport).order_by(desc(ResearchReport.created_at))
    if symbol and symbol.strip():
        stmt = stmt.where(ResearchReport.subject_symbol == symbol.strip().upper())
    rows = db.scalars(stmt).all()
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
    """
    Exports a human-reviewed (`APPROVED` / `ARCHIVED`) report to the local Obsidian vault.
    SECURITY ENFORCEMENT:
    1) Rejects unreviewed `DRAFT` reports with `409 REPORT_NOT_APPROVED`!
    2) Rejects `../` or drive-path `subfolder` escapes with `403 PATH_TRAVERSAL_BLOCKED`!
    """
    r = db.get(ResearchReport, report_id)
    if r is None:
        raise AquilaError("REPORT_NOT_FOUND", f"Report '{report_id}' not found.", status_code=404)
    if r.status not in {"APPROVED", "ARCHIVED"}:
        raise AquilaError(
            "REPORT_NOT_APPROVED",
            f"Report '{report_id}' has status '{r.status}'. Human review approval is required before exporting to Obsidian.",
            status_code=409,
        )

    cfg = get_active_settings()
    fname = req.filename or f"{r.subject_symbol or 'AQUILA'}_{r.as_of_date or 'brief'}_{r.report_id[:8]}.md"
    # Update YAML frontmatter status in exported Markdown to reflect APPROVED status
    md_out = r.markdown_content.replace("status: DRAFT", f"status: {r.status}", 1)
    try:
        out_path = export_markdown_to_obsidian(
            vault_path=cfg.obsidian_vault_path,
            filename=fname,
            markdown_content=md_out,
            subfolder=req.subfolder,
            overwrite=req.overwrite,
        )
    except PermissionError as exc:
        raise AquilaError("PATH_TRAVERSAL_BLOCKED", str(exc), status_code=403)
    except FileExistsError as exc:
        raise AquilaError("OBSIDIAN_NOTE_EXISTS", str(exc), status_code=409)
    except FileNotFoundError as exc:
        raise AquilaError("OBSIDIAN_VAULT_NOT_FOUND", str(exc), status_code=404)

    r.obsidian_path = str(out_path)
    db.commit()
    return {"report_id": r.report_id, "obsidian_path": str(out_path), "overwritten": req.overwrite}


@router.get("/knowledge/search")
def search_knowledge_endpoint(
    q: str = Query(..., min_length=1),
    top_k: int = 5,
    as_of_date: date | None = None,
) -> dict[str, Any]:
    cfg = get_active_settings()
    return search_obsidian_knowledge_base(
        query=q,
        vault_path=cfg.obsidian_vault_path,
        knowledge_python_exe=cfg.knowledge_os_python_exe,
        top_k=top_k,
        as_of_date=as_of_date,
    )
