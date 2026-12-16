from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from adapters.gnucash.csv_mapper import probe_gnucash
from adapters.knime.workflow_runner import probe_knime_workspace
from adapters.knowledge_rag.obsidian_rag import probe_obsidian_and_rag
from adapters.metabase.health import probe_metabase_health
from adapters.moomoo.permissions import probe_moomoo_opend
from adapters.openbb.version_probe import probe_openbb_environment
from adapters.tradingagents.version_probe import probe_tradingagents
from app.core.config import Settings, get_settings
from app.models.entities import IntegrationRecord
from app.services.ai_config_store import get_public_ai_status
from workers.qlib.runner import probe_qlib_worker


def probe_all_integrations(db: Session, settings: Settings | None = None) -> list[dict[str, Any]]:
    cfg = settings or get_settings()

    obb = probe_openbb_environment(cfg.openbb_base_url, cfg.openbb_python_exe)
    qlib_info = probe_qlib_worker(cfg.qlib_python_exe, cfg.qlib_data_dir)
    mb = probe_metabase_health(cfg.metabase_base_url)
    ta = probe_tradingagents(cfg.tradingagents_python_exe, cfg.tradingagents_cli_exe)
    knime = probe_knime_workspace(cfg.knime_workspace_path)
    moomoo = probe_moomoo_opend(cfg.moomoo_opend_host, cfg.moomoo_opend_port)
    gnucash = probe_gnucash()
    obs = probe_obsidian_and_rag(cfg.obsidian_vault_path, cfg.knowledge_os_python_exe)
    ai_status = get_public_ai_status(cfg)

    fincept_exists = Path("C:/Program Files/FinceptTerminalCommunity/FinceptTerminal.exe").exists()
    pbi_exists = Path("C:/Program Files/Microsoft Power BI Desktop").exists()

    catalog = [
        {
            "code": "openbb_odp",
            "name": "OpenBB ODP",
            "role": "Financial Data Connection & Provider Gateway",
            "priority": "P0",
            "status": obb["status"],
            "version": obb.get("version"),
            "endpoint_or_path": cfg.openbb_base_url,
            "details": obb,
        },
        {
            "code": "qlib_engine",
            "name": "Microsoft Qlib + LightGBM Worker",
            "role": "Isolated Quantitative Experiment & ML Engine",
            "priority": "P0",
            "status": qlib_info["status"],
            "version": qlib_info.get("version"),
            "endpoint_or_path": cfg.qlib_python_exe,
            "details": qlib_info,
        },
        {
            "code": "metabase_bi",
            "name": "Metabase BI",
            "role": "Read-Only Research Mart Exploration & Dashboards",
            "priority": "P0",
            "status": mb["status"],
            "version": "Docker / Local",
            "endpoint_or_path": cfg.metabase_base_url,
            "details": mb,
        },
        {
            "code": "tradingagents",
            "name": "TradingAgents CLI",
            "role": "External Multi-Role AI Equity Research Workflow",
            "priority": "P1",
            "status": ta["status"],
            "version": ta.get("version"),
            "endpoint_or_path": cfg.tradingagents_cli_exe,
            "details": ta,
        },
        {
            "code": "lightweight_charts",
            "name": "TradingView Lightweight Charts",
            "role": "Native Workstation Financial OHLCV & Indicator Canvas",
            "priority": "P1",
            "status": "AVAILABLE",
            "version": "5.x (Open Source Apache-2.0)",
            "endpoint_or_path": "apps/web (React Component)",
            "details": {"attribution_displayed": True, "website_scraping": False},
        },
        {
            "code": "knime_etl",
            "name": "KNIME Analytics Platform",
            "role": "Visual ETL & Data Quality Exchange",
            "priority": "P1",
            "status": knime["status"],
            "version": "Desktop Workspace",
            "endpoint_or_path": cfg.knime_workspace_path,
            "details": knime,
        },
        {
            "code": "fincept_terminal",
            "name": "Fincept Terminal",
            "role": "External Research Reference & Cross-Check Terminal",
            "priority": "P1",
            "status": "AVAILABLE" if fincept_exists else "NOT_INSTALLED",
            "version": "Community Edition" if fincept_exists else None,
            "endpoint_or_path": "C:/Program Files/FinceptTerminalCommunity/FinceptTerminal.exe",
            "details": {"installed": fincept_exists, "mode": "manual_cross_check_and_csv_exchange"},
        },
        {
            "code": "moomoo_opend",
            "name": "Moomoo OpenAPI / OpenD",
            "role": "Optional Read-Only Quote Supplement (Zero Trading)",
            "priority": "P2",
            "status": moomoo["status"],
            "version": "Desktop / OpenD",
            "endpoint_or_path": f"{cfg.moomoo_opend_host}:{cfg.moomoo_opend_port}",
            "details": moomoo,
        },
        {
            "code": "powerbi_desktop",
            "name": "Microsoft Power BI Desktop",
            "role": "Thematic Attribution & Mart Reporting",
            "priority": "P2",
            "status": "AVAILABLE" if pbi_exists else "NOT_INSTALLED",
            "version": "Desktop" if pbi_exists else None,
            "endpoint_or_path": "C:/Program Files/Microsoft Power BI Desktop",
            "details": {"installed": pbi_exists, "connects_to": ["mart.*", "data/gold/*.parquet"]},
        },
        {
            "code": "gnucash_ledger",
            "name": "GnuCash Double-Entry Accounting",
            "role": "Simulated Portfolio Double-Entry CSV Exchange",
            "priority": "P2",
            "status": gnucash["status"],
            "version": "Desktop x86" if gnucash["installed"] else None,
            "endpoint_or_path": gnucash["install_dir"],
            "details": gnucash,
        },
        {
            "code": "gemini_ai_director",
            "name": "Google Gemini AI (Research Director)",
            "role": "Evidence-Grounded LLM Synthesis & Copilot Reasoning",
            "priority": "P0",
            "status": "AVAILABLE" if ai_status["configured"] else "INSTALLED_NOT_VERIFIED",
            "version": ai_status["model"],
            "endpoint_or_path": "https://generativelanguage.googleapis.com/v1beta",
            "details": {
                "provider": ai_status["provider"],
                "configured": ai_status["configured"],
                "key_source": ai_status["key_source"],
                "mode_label": ai_status["mode_label"],
            },
        },
        {
            "code": "obsidian_lancedb_rag",
            "name": "Obsidian + LanceDB / Okapi-BM25 RAG",
            "role": "Research Knowledge Base & Document Retrieval",
            "priority": "P0",
            "status": obs["status"],
            "version": "Learning OS V3.0 (lancedb 0.42)",
            "endpoint_or_path": cfg.obsidian_vault_path,
            "details": obs,
        },
    ]

    now = datetime.now(timezone.utc)
    for entry in catalog:
        existing = db.scalar(select(IntegrationRecord).where(IntegrationRecord.code == entry["code"]))
        if existing is None:
            db.add(
                IntegrationRecord(
                    code=entry["code"],
                    name=entry["name"],
                    role=entry["role"],
                    priority=entry["priority"],
                    status=entry["status"],
                    version=entry["version"],
                    endpoint_or_path=entry["endpoint_or_path"],
                    details_json=entry["details"],
                    checked_at=now,
                )
            )
        else:
            existing.status = entry["status"]
            existing.version = entry["version"]
            existing.endpoint_or_path = entry["endpoint_or_path"]
            existing.details_json = entry["details"]
            existing.checked_at = now
    db.commit()
    return catalog
