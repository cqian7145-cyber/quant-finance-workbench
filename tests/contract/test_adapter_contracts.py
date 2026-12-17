from __future__ import annotations

from datetime import date, datetime, timezone
from adapters.llm.gemini_client import SUPPORTED_GEMINI_MODELS, GeminiAdapter, _extract_json_object
from adapters.openbb.mapper import map_openbb_historical_bars
from adapters.sec.companyfacts import extract_financial_facts
from adapters.sec.submissions import extract_filings_from_submissions
from adapters.tradingagents.parser import parse_tradingagents_markdown


def test_sec_submissions_and_xbrl_companyfacts_adapter_contract() -> None:
    """Mock SEC JSON fixture (clearly labeled) verifying adapter output schema & PIT timestamp separation."""
    mock_submissions = {
        "filings": {
            "recent": {
                "accessionNumber": ["0000950170-24-118967"],
                "form": ["10-Q"],
                "filingDate": ["2024-10-30"],
                "reportDate": ["2024-09-30"],
                "acceptanceDateTime": ["2024-10-30T20:15:00.000Z"],
                "primaryDocument": ["msft-20240930.htm"],
            }
        }
    }
    filings = extract_filings_from_submissions(mock_submissions, cik10="0000789019")
    assert len(filings) == 1
    f0 = filings[0]
    assert f0["form_type"] == "10-Q"
    assert f0["report_date"] == date(2024, 9, 30)
    assert f0["filing_date"] == date(2024, 10, 30)
    assert f0["accepted_at"] == datetime(2024, 10, 30, 20, 15, tzinfo=timezone.utc)
    assert "Archives/edgar/data/789019/000095017024118967/msft-20240930.htm" in f0["filing_url"]

    mock_facts = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {
                                "start": "2024-07-01",
                                "end": "2024-09-30",
                                "val": 65585000000,
                                "accn": "0000950170-24-118967",
                                "fy": 2025,
                                "fp": "Q1",
                                "form": "10-Q",
                                "filed": "2024-10-30",
                            }
                        ],
                        # Wrong unit must be rejected by unit contract guard!
                        "shares": [
                            {
                                "end": "2024-09-30",
                                "val": 7430000000,
                                "accn": "0000950170-24-118967",
                                "form": "10-Q",
                                "filed": "2024-10-30",
                            }
                        ],
                    }
                }
            }
        }
    }
    extracted = extract_financial_facts(
        mock_facts,
        source_url="https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json",
        filing_acceptance_by_accession={"0000950170-24-118967": f0["accepted_at"]},
    )
    assert len(extracted) == 1
    fact = extracted[0]
    assert fact["canonical_metric"] == "revenue"
    assert fact["unit"] == "USD"
    assert fact["period_end"] == date(2024, 9, 30)
    assert fact["available_at"] == datetime(2024, 10, 30, 20, 15, tzinfo=timezone.utc)
    assert fact["available_at"].date() > fact["period_end"]


def test_openbb_and_tradingagents_adapter_contracts() -> None:
    """Mock vendor payloads verifying OpenBB V5 & TradingAgents Markdown mappers."""
    obb_payload = {
        "results": [
            {
                "date": "2025-01-15T00:00:00",
                "open": 418.5,
                "high": 426.0,
                "low": 417.2,
                "close": 424.8,
                "volume": 21500000,
            }
        ]
    }
    bars = map_openbb_historical_bars("MSFT", obb_payload, provider="yfinance")
    assert len(bars) == 1
    assert bars[0]["symbol"] == "MSFT"
    assert bars[0]["trade_date"] == date(2025, 1, 15)
    assert bars[0]["delay_status"] == "PROVIDER_DELAYED"
    assert bars[0]["source_name"] == "openbb_yfinance"

    ta_md = "# NVDA Research\nSummary paragraph on datacenter GPUs.\n- Strong gross margin expansion\n- Valuation compression risk if capex slows"
    parsed = parse_tradingagents_markdown(ta_md, symbol="NVDA", as_of_date=date(2025, 2, 1))
    assert parsed["review_status"] == "DRAFT"
    assert len(parsed["bull_case"]) >= 1
    assert len(parsed["bear_case"]) >= 1


def test_gemini_adapter_header_auth_and_json_contract() -> None:
    """Verifies GeminiAdapter uses x-goog-api-key header (never URL query key) and parses structured JSON."""
    adapter = GeminiAdapter(api_key="AIzaSyMockTestKey9876", model="gemini-2.5-flash")
    endpoint = adapter._endpoint()
    headers = adapter._headers()

    assert "AIzaSyMockTestKey9876" not in endpoint
    assert endpoint.endswith("/models/gemini-2.5-flash:generateContent")
    assert headers["x-goog-api-key"] == "AIzaSyMockTestKey9876"

    mock_gemini_payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": '```json\n{"summary": "Grounded in [CLAIM-XBRL-01].", "hypotheses": ["H1"], "bull_case": ["B1"], "bear_case": ["BR1"], "risks": ["R1"], "unknowns": ["U1"]}\n```'
                        }
                    ]
                }
            }
        ]
    }
    raw = GeminiAdapter._extract_candidate_text(mock_gemini_payload)
    structured = _extract_json_object(raw)
    assert "[CLAIM-XBRL-01]" in structured["summary"]
    assert structured["hypotheses"] == ["H1"]

    # Verify Gemini 4 Hydrogen/Neon/Carbon & 3.5 Flash-Lite are registered and thought parts are skipped
    model_ids = {m["id"] for m in SUPPORTED_GEMINI_MODELS}
    assert {"gemini-4-hydrogen", "gemini-4-neon", "gemini-4-carbon", "gemini-3.5-flash-lite"}.issubset(model_ids)
    thought_payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "Internal reasoning chain...", "thought": True},
                        {"text": "READY"},
                    ]
                }
            }
        ]
    }
    assert GeminiAdapter._extract_candidate_text(thought_payload) == "READY"

