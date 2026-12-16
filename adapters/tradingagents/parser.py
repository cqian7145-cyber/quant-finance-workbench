from __future__ import annotations

from datetime import date
from typing import Any


def parse_tradingagents_markdown(
    markdown_text: str,
    symbol: str,
    as_of_date: date,
) -> dict[str, Any]:
    """Parses raw Markdown exported by TradingAgents CLI into AQUILA's structured draft schema."""
    lines = [ln.strip() for ln in markdown_text.splitlines() if ln.strip()]
    summary = next((ln for ln in lines if not ln.startswith("#")), "TradingAgents multi-agent research output.")
    bullets = [ln.lstrip("-* ").strip() for ln in lines if ln.startswith(("-", "*"))]

    return {
        "title": f"{symbol.upper()} — TradingAgents External Workflow Draft",
        "as_of_date": as_of_date.isoformat(),
        "summary": summary[:500],
        "facts": bullets[:4],
        "calculations": [],
        "hypotheses": ["External TradingAgents multi-role synthesis; cross-verify all figures against AQUILA SEC/FRED evidence."],
        "bull_case": [b for b in bullets if any(w in b.lower() for w in ("growth", "margin", "upside", "moat", "strong"))][:3],
        "bear_case": [b for b in bullets if any(w in b.lower() for w in ("risk", "downside", "competition", "valuation", "headwind"))][:3],
        "risks": ["External LLM workflow output may contain unverified assumptions until matched to SEC accession numbers."],
        "unknowns": [],
        "evidence_ids": [],
        "limitations": ["Generated via external TradingAgents CLI subprocess; requires human review and AQUILA evidence linking."],
        "review_status": "DRAFT",
    }
