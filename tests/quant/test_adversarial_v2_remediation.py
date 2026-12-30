from __future__ import annotations

import json
import math
import os
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from adapters.fred.client import estimate_macro_available_date
from adapters.fred.vintage import filter_macro_point_in_time
from adapters.knowledge_rag.obsidian_rag import (
    export_markdown_to_obsidian,
    search_obsidian_knowledge_base,
)
from adapters.sec.companyfacts import compute_pit_ttm_flow, extract_financial_facts
from adapters.sec.filing_text import extract_10k_10q_narrative_sections
from app.core.config import Settings, get_settings
from app.core.errors import AquilaError
from app.db.session import DatabaseRuntime, db_runtime, initialize_database
from app.main import app
from app.models.entities import CorporateAction, DailyBar, FinancialFact, Portfolio, ResearchReport, Security
from app.services.ai_config_store import resolve_ai_config, save_local_ai_config
from app.services.ai_research import verify_and_sanitize_llm_citations
from app.services.backtest_engine import run_backtest
from app.services.data_pipeline import build_research_dataset, compute_dataframe_content_hash
from app.services.factor_engine import compute_all_factors_dataframe, compute_newey_west_hac_tstat
from app.services.model_engine import run_model_experiment
from app.services.portfolio_ledger import rebuild_portfolio_ledger, record_simulated_transaction
from app.services.seed_catalog import seed_reference_catalog


@pytest.fixture()
def v2_db(tmp_path: Path) -> tuple[Session, Settings]:
    db_file = tmp_path / "test_v2_adversarial.sqlite3"
    data_dir = tmp_path / "data"
    cfg = Settings(
        DATABASE_URL=f"sqlite:///{db_file.as_posix()}",
        DATA_ROOT=str(data_dir),
    )
    rt = DatabaseRuntime()
    eng = rt.configure(url=f"sqlite:///{db_file.as_posix()}", settings=cfg)
    initialize_database(eng)
    assert rt.session_factory is not None
    session = rt.session_factory()
    seed_reference_catalog(session)
    try:
        yield session, cfg
    finally:
        session.close()
        eng.dispose()


def test_p0_1_high_dividend_backtest_no_phantom_mtm_cliff(v2_db: tuple[Session, Settings]) -> None:
    """
    Adversarial regression for Audit Defect #1:
    Flat historical stock where split-only `open_raw = close_raw = 100.0`, while dividend-adjusted
    `adjusted_close = 80.0` (20% cumulative future dividend discount).
    With 0 bps costs, buying at t+1 open and marking to market at t+1 close MUST yield 0.0% return and 0.0% drawdown!
    """
    db, cfg = v2_db
    for sym in ("MSFT", "SPY"):
        sec = db.query(Security).filter_by(canonical_symbol=sym).one()
        for d in pd.bdate_range("2022-01-03", periods=15).date:
            db.add(
                DailyBar(
                    security_id=sec.security_id,
                    symbol=sym,
                    trade_date=d,
                    open_raw=Decimal("100.00"),
                    high_raw=Decimal("100.00"),
                    low_raw=Decimal("100.00"),
                    close_raw=Decimal("100.00"),
                    adjusted_close=Decimal("80.00"),  # 20% lower due to backward dividend adjustment
                    volume=1_000_000,
                    adjustment_method="SPLIT_ADJUSTED",
                    source_name="mock_div_test",
                )
            )
    db.commit()

    ds = build_research_dataset(db, name="div_basis_ds", symbols=["MSFT", "SPY"], settings=cfg)
    bt = run_backtest(
        db,
        dataset_id=ds.dataset_id,
        top_k=1,
        commission_bps=0.0,
        slippage_bps=0.0,
        rebalance_frequency="WEEKLY",
        settings=cfg,
    )
    metrics = bt.summary_json["metrics"]
    assert math.isclose(metrics["cumulative_return"], 0.0, abs_tol=1e-6)
    assert math.isclose(metrics["max_drawdown"], 0.0, abs_tol=1e-6)


def test_p0_2_ten_for_one_stock_split_market_cap_and_bp_continuity(v2_db: tuple[Session, Settings]) -> None:
    """
    Adversarial regression for Audit Defect #2:
    NVDA undergoes a 10-for-1 split on 2024-06-10.
    Pre-split split-adjusted `close_raw` is $120 (true unadjusted trade price was $1,200) with 2.5B unsplit SEC shares -> $3,000B mkt cap.
    Post-split `close_raw` is $120 with 25B split SEC shares -> $3,000B mkt cap.
    With $60B Stockholders' Equity, `book_to_market_pit` MUST stay continuous at 60 / 3000 = 0.0200 across the split!
    """
    db, cfg = v2_db
    nvda = db.query(Security).filter_by(canonical_symbol="NVDA").one()
    db.add(
        CorporateAction(
            security_id=nvda.security_id,
            action_type="SPLIT",
            ex_date=date(2024, 6, 10),
            ratio=Decimal("10.0"),
        )
    )
    db.add_all(
        [
            FinancialFact(
                security_id=nvda.security_id,
                concept="StockholdersEquity",
                canonical_metric="stockholders_equity",
                statement_type="BALANCE_SHEET",
                unit="USD",
                value=Decimal("60000000000"),
                period_end=date(2024, 4, 28),
                available_at=datetime(2024, 5, 29, 21, 0, tzinfo=timezone.utc),
                source_url="https://data.sec.gov/mock/nvda_q1",
            ),
            # Pre-split filing: 2.5B unadjusted shares
            FinancialFact(
                security_id=nvda.security_id,
                concept="EntityCommonStockSharesOutstanding",
                canonical_metric="shares_outstanding",
                statement_type="SHARES",
                unit="shares",
                value=Decimal("2500000000"),
                period_end=date(2024, 4, 28),
                available_at=datetime(2024, 5, 29, 21, 0, tzinfo=timezone.utc),
                source_url="https://data.sec.gov/mock/nvda_q1",
            ),
            # Post-split filing: 25B split-adjusted shares
            FinancialFact(
                security_id=nvda.security_id,
                concept="EntityCommonStockSharesOutstanding",
                canonical_metric="shares_outstanding",
                statement_type="SHARES",
                unit="shares",
                value=Decimal("25000000000"),
                period_end=date(2024, 7, 28),
                available_at=datetime(2024, 8, 28, 21, 0, tzinfo=timezone.utc),
                source_url="https://data.sec.gov/mock/nvda_q2",
            ),
        ]
    )
    for d in (date(2024, 6, 5), date(2024, 9, 3)):
        db.add(
            DailyBar(
                security_id=nvda.security_id,
                symbol="NVDA",
                trade_date=d,
                open_raw=Decimal("120.0"),
                high_raw=Decimal("121.0"),
                low_raw=Decimal("119.0"),
                close_raw=Decimal("120.0"),
                adjusted_close=Decimal("120.0"),
                volume=10_000_000,
                adjustment_method="SPLIT_ADJUSTED",
                source_name="mock_split_test",
            )
        )
    db.commit()

    ds = build_research_dataset(db, name="split_cap_ds", symbols=["NVDA"], settings=cfg)
    panel = compute_all_factors_dataframe(db, ds, horizon_days=1, settings=cfg)
    pre_bp = float(panel.loc[panel["trade_date"] == date(2024, 6, 5), "book_to_market_pit"].iloc[0])
    post_bp = float(panel.loc[panel["trade_date"] == date(2024, 9, 3), "book_to_market_pit"].iloc[0])

    assert math.isclose(pre_bp, 0.02, rel_tol=1e-5)
    assert math.isclose(post_bp, 0.02, rel_tol=1e-5)


def test_p0_3_sec_xbrl_3m_vs_9m_ytd_separation_ttm_and_10k_sections() -> None:
    """
    Adversarial regression for Audit Defect #3 & #10:
    1) Same 10-Q accession contains both 3M single quarter ($60B) and 9M YTD ($175B) + dimensional segment noise ($12B).
    2) Verifies Q4 derivation from FY_12M ($220B) - YTD_9M ($160B) = $60B, and exact 4Q TTM sum!
    3) Verifies 10-K HTML narrative extractor skips short TOC lines and chunks Item 1A & Item 7.
    """
    mock_xbrl = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            # Dimensional segment breakdown — MUST be ignored!
                            {
                                "start": "2024-07-01",
                                "end": "2024-09-30",
                                "val": 12_000_000_000,
                                "accn": "0001-24-000003",
                                "form": "10-Q",
                                "filed": "2024-11-01",
                                "segment": {"dimension": "us-gaap:StatementBusinessSegmentsAxis", "value": "Cloud"},
                            },
                            # Prior FY 2023 full year ($220B) + 9M YTD 2023 ($160B) -> implies Q4 2023 = $60B!
                            {
                                "start": "2023-01-01",
                                "end": "2023-09-30",
                                "val": 160_000_000_000,
                                "accn": "0001-23-000003",
                                "form": "10-Q",
                                "filed": "2023-11-01",
                            },
                            {
                                "start": "2023-01-01",
                                "end": "2023-12-31",
                                "val": 220_000_000_000,
                                "accn": "0001-24-000000",
                                "form": "10-K",
                                "filed": "2024-02-15",
                            },
                            # 2024 Q1 ($55B), Q2 ($60B), and Q3 10-Q containing BOTH 9M YTD ($175B) and 3M Single ($60B)!
                            {
                                "start": "2024-01-01",
                                "end": "2024-03-31",
                                "val": 55_000_000_000,
                                "accn": "0001-24-000001",
                                "form": "10-Q",
                                "filed": "2024-05-01",
                            },
                            {
                                "start": "2024-04-01",
                                "end": "2024-06-30",
                                "val": 60_000_000_000,
                                "accn": "0001-24-000002",
                                "form": "10-Q",
                                "filed": "2024-08-01",
                            },
                            {
                                "start": "2024-01-01",
                                "end": "2024-09-30",
                                "val": 175_000_000_000,
                                "accn": "0001-24-000003",
                                "form": "10-Q",
                                "filed": "2024-11-01",
                            },
                            {
                                "start": "2024-07-01",
                                "end": "2024-09-30",
                                "val": 60_000_000_000,
                                "accn": "0001-24-000003",
                                "form": "10-Q",
                                "filed": "2024-11-01",
                            },
                        ]
                    }
                }
            }
        }
    }
    facts = extract_financial_facts(mock_xbrl, source_url="https://data.sec.gov/mock")
    q3_2024 = [f for f in facts if f["period_end"] == date(2024, 9, 30)]
    kinds = {f["dimensions"]["period_kind"]: float(f["value"]) for f in q3_2024}
    assert kinds == {"Q_SINGLE": 60_000_000_000.0, "YTD_9M": 175_000_000_000.0}

    # TTM as of Nov 15, 2024 = Q4'23 ($60B) + Q1'24 ($55B) + Q2'24 ($60B) + Q3'24 ($60B) = $235B!
    ttm_val, basis = compute_pit_ttm_flow(
        facts, decision_ts=datetime(2024, 11, 15, 23, 0, tzinfo=timezone.utc)
    )
    assert basis == "TTM_4Q"
    assert ttm_val == 235_000_000_000.0

    # Test 10-K HTML section parser
    risk_body = " ".join(["Supply chain concentration and AI datacenter capex execution risk."] * 30)
    mda_body = " ".join(["Cloud gross margin expanded 180 bps driven by enterprise workload migration."] * 30)
    html_10k = f"""
    <html><body>
      <p>ITEM 1A. RISK FACTORS ..... 12</p>
      <p>ITEM 7. MANAGEMENT'S DISCUSSION ..... 45</p>
      <h2>ITEM 1A. RISK FACTORS</h2>
      <p>{risk_body}</p>
      <h2>ITEM 1B. UNRESOLVED STAFF COMMENTS</h2>
      <p>None.</p>
      <h2>ITEM 7. MANAGEMENT'S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION</h2>
      <p>{mda_body}</p>
      <h2>ITEM 7A. QUANTITATIVE AND QUALITATIVE DISCLOSURES</h2>
    </body></html>
    """
    chunks = extract_10k_10q_narrative_sections(html_10k, "10-K")
    codes = {c["section_code"] for c in chunks}
    assert "ITEM_1A_RISK" in codes and "ITEM_7_MDA" in codes


def test_p0_4_security_path_traversal_dpapi_exfiltration_csrf_and_draft_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Adversarial regression for Audit Defect #4 & #10:
    - Obsidian `subfolder='../../escape'` blocked with PermissionError / 403.
    - Exporting unapproved DRAFT report blocked with 409 REPORT_NOT_APPROVED.
    - Saved Gemini API key encrypted via DPAPI on Windows (`dpapi:...`, raw secret not on disk).
    - `/api/v1/ai/test` blocks saved-key exfiltration to untrusted `api_base`.
    - Cross-site browser Origin POST blocked with 403 CSRF_ORIGIN_REJECTED.
    - Citation verifier strips fabricated `[CLAIM-FAKE-99]` tags.
    """
    vault = tmp_path / "SafeVault"
    vault.mkdir()
    with pytest.raises(PermissionError):
        export_markdown_to_obsidian(
            vault_path=str(vault),
            filename="leak.md",
            markdown_content="escaped",
            subfolder="../../outside_vault",
        )

    db_file = tmp_path / "sec_v2.sqlite3"
    data_dir = tmp_path / "data"
    cfg = Settings(
        DATABASE_URL=f"sqlite:///{db_file.as_posix()}",
        DATA_ROOT=str(data_dir),
        OBSIDIAN_VAULT_PATH=str(vault),
    )
    get_settings.cache_clear()
    monkeypatch.setattr("app.api.v1.router.get_settings", lambda: cfg)

    # Save Gemini secret and verify DPAPI encryption at rest on Windows
    secret_key = "AIzaSySuperSecretVaultTestKey998877"
    save_local_ai_config(provider="gemini", model="gemini-4-hydrogen", api_key=secret_key, settings=cfg)
    vault_json_raw = (data_dir / "ai_provider_config.json").read_text(encoding="utf-8")
    if os.name == "nt":
        assert secret_key not in vault_json_raw
        assert "dpapi:" in vault_json_raw
    assert resolve_ai_config(cfg).api_key == secret_key

    eng = db_runtime.configure(url=f"sqlite:///{db_file.as_posix()}", settings=cfg)
    initialize_database(eng)
    assert db_runtime.session_factory is not None
    with db_runtime.session_factory() as db:
        seed_reference_catalog(db)
        draft_rep = ResearchReport(
            title="MSFT Draft",
            subject_symbol="MSFT",
            status="DRAFT",
            markdown_content="# Draft Content",
        )
        db.add(draft_rep)
        db.commit()
        rep_id = draft_rep.report_id

    client = TestClient(app)

    # 1) Cross-site CSRF guard blocks untrusted browser Origin without X-Aquila-Session-Token
    csrf_res = client.post(
        "/api/v1/watchlist",
        headers={"Origin": "https://malicious-site.invalid"},
        json={"symbol": "MSFT"},
    )
    assert csrf_res.status_code == 403
    assert csrf_res.json()["error"]["code"] == "CSRF_ORIGIN_REJECTED"

    # 2) Key exfiltration guard blocks sending stored vault secret to attacker api_base
    exfil_res = client.post(
        "/api/v1/ai/test",
        json={"provider": "gemini", "api_base": "https://attacker-collector.invalid/v1beta"},
    )
    assert exfil_res.status_code == 403
    assert exfil_res.json()["error"]["code"] == "AI_KEY_EXFILTRATION_GUARD"

    # 3) Unapproved DRAFT report cannot be exported to Obsidian
    draft_exp = client.post(f"/api/v1/reports/{rep_id}/export-obsidian", json={"overwrite": False})
    assert draft_exp.status_code == 409
    assert draft_exp.json()["error"]["code"] == "REPORT_NOT_APPROVED"

    # Approve report, then attempt path traversal over HTTP -> 403 PATH_TRAVERSAL_BLOCKED
    client.post(f"/api/v1/reports/{rep_id}/review", json={"status": "APPROVED"})
    trav_res = client.post(
        f"/api/v1/reports/{rep_id}/export-obsidian",
        json={"subfolder": "../../escape_attempt", "overwrite": False},
    )
    assert trav_res.status_code == 403
    assert trav_res.json()["error"]["code"] == "PATH_TRAVERSAL_BLOCKED"

    # 4) Deterministic Citation Verifier strips hallucinated claim tags
    sanitized, audit = verify_and_sanitize_llm_citations(
        {
            "summary": "Revenue grew strongly [CLAIM-XBRL-01] alongside secret guidance [CLAIM-HALLUCINATED-99].",
            "hypotheses": ["Margin expansion [CLAIM-XBRL-01]"],
            "bull_case": [],
            "bear_case": [],
            "risks": [],
            "unknowns": [],
        },
        valid_claim_ids={"CLAIM-XBRL-01"},
    )
    assert "[CLAIM-XBRL-01]" in sanitized["summary"]
    assert "CLAIM-HALLUCINATED-99" not in sanitized["summary"]
    assert audit["hallucinated_claims_stripped"] == ["CLAIM-HALLUCINATED-99"]
    assert audit["integrity_passed"] is False
    eng.dispose()


def test_p0_5_gips_twr_cash_flow_invariance_and_backdated_timeline_guard(
    v2_db: tuple[Session, Settings]
) -> None:
    """
    Adversarial regression for Audit Defect #5:
    - External `CASH_ADJUST` deposit of +$50,000 into a $100,000 cash portfolio MUST yield 0.0% TWR (`unit_nav == 1.0`), NOT +50%!
    - Back-dated BUY inserted BEFORE a later deposit must fail if intermediate historical cash would go negative!
    """
    db, _ = v2_db
    p = Portfolio(name="GIPS Audit Portfolio", initial_cash=Decimal("100000.00"), base_currency="USD")
    db.add(p)
    db.commit()

    # Deposit +$50,000 on June 20 -> total_equity = $150,000, but investment TWR MUST remain 0.0%!
    record_simulated_transaction(
        db, p.portfolio_id, "CASH_ADJUST", date(2024, 6, 20), cash_amount=50000.0, note="External capital injection"
    )
    st = rebuild_portfolio_ledger(db, p.portfolio_id)
    assert math.isclose(st["total_equity"], 150000.0, abs_tol=1e-2)
    assert math.isclose(st["unit_nav"], 1.0, abs_tol=1e-6)
    assert math.isclose(st["total_return"], 0.0, abs_tol=1e-6)

    # Attempt back-dated BUY of $120,000 on June 10 (when cash was only $100,000, even though final cash is $150,000!)
    with pytest.raises(AquilaError) as exc_info:
        record_simulated_transaction(
            db, p.portfolio_id, "BUY", date(2024, 6, 10), symbol="MSFT", quantity=300, price=400.0
        )
    assert exc_info.value.code == "INSUFFICIENT_SIMULATED_CASH"


def test_p1_hac_tstat_cell_content_hash_fred_lag_and_obsidian_pit(tmp_path: Path) -> None:
    """
    Adversarial regression for Audit Defects #7, #8, #9, and #10 (Obsidian note PIT leakage):
    """
    # 1) Newey-West HAC t-stat deflates overlapping 5-day autocorrelated series vs naive iid t-stat
    rng = np.random.default_rng(42)
    innovations = rng.normal(loc=0.015, scale=0.08, size=204)
    overlapping_5d = np.convolve(innovations, np.ones(5) / 5.0, mode="valid")
    naive_t = float(np.mean(overlapping_5d) / (np.std(overlapping_5d, ddof=1) / math.sqrt(len(overlapping_5d))))
    hac_t = compute_newey_west_hac_tstat(overlapping_5d, max_lag=4)
    assert abs(hac_t) < abs(naive_t) * 0.75

    # 2) Cell-level DataFrame SHA-256 changes even when row count, dates, and symbols stay identical
    df_a = pd.DataFrame({"symbol": ["MSFT", "AAPL"], "trade_date": [date(2024, 1, 2), date(2024, 1, 2)], "close": [400.00, 185.00]})
    df_b = pd.DataFrame({"symbol": ["MSFT", "AAPL"], "trade_date": [date(2024, 1, 2), date(2024, 1, 2)], "close": [400.01, 185.00]})
    assert compute_dataframe_content_hash(df_a) != compute_dataframe_content_hash(df_b)

    # 3) FRED monthly March 2024 CPI (`2024-03-01`) is NOT visible on March 15 or April 1 (statutory lag -> mid-April)
    avail_cpi = estimate_macro_available_date(date(2024, 3, 1), "Monthly", lag_days=18)
    assert avail_cpi == date(2024, 4, 18)
    obs = [{"observation_date": date(2024, 3, 1), "vintage_date": avail_cpi, "value": 312.2}]
    assert filter_macro_point_in_time(obs, decision_date=date(2024, 4, 5)) == []
    assert len(filter_macro_point_in_time(obs, decision_date=date(2024, 4, 20))) == 1

    # 4) Obsidian PIT filter blocks future notes during historical `as_of_date` queries
    vault = tmp_path / "PitVault"
    (vault / "10-企业研究").mkdir(parents=True)
    (vault / "10-企业研究" / "2023_note.md").write_text(
        "---\nas_of_date: 2023-05-10\n---\nMSFT cloud thesis 2023.", encoding="utf-8"
    )
    (vault / "10-企业研究" / "2026_future_note.md").write_text(
        "---\nas_of_date: 2026-08-01\n---\nMSFT future 2026 earnings leak.", encoding="utf-8"
    )
    pit_hits = search_obsidian_knowledge_base(
        query="MSFT",
        vault_path=str(vault),
        knowledge_python_exe="",
        as_of_date=date(2023, 12, 31),
    )
    joined_snippets = " ".join(r["snippet"] for r in pit_hits["results"])
    assert "2023" in joined_snippets
    assert "2026" not in joined_snippets


def test_p1_qlib_dataset_handler_and_walk_forward_retraining_subprocess(
    v2_db: tuple[Session, Settings]
) -> None:
    """
    Adversarial regression for Audit Defect #6:
    Verifies daily cross-sectional alpha preprocessing + isolated Qlib DataHandlerLP/CSZScoreNorm
    + Walk-Forward Rolling Retraining across multi-quarter test splits!
    """
    db, cfg = v2_db
    syms = ["MSFT", "AAPL", "NVDA", "GOOGL", "AMZN", "META"]
    bdays = pd.bdate_range("2023-01-03", periods=220).date.tolist()
    rng = np.random.default_rng(7)

    for idx_s, sym in enumerate(syms):
        sec = db.query(Security).filter_by(canonical_symbol=sym).one()
        px_val = 100.0 + idx_s * 10.0
        for d in bdays:
            ret = 0.0005 * (idx_s + 1) + float(rng.normal(0.0, 0.012))
            px_val = max(10.0, px_val * (1.0 + ret))
            px_d = Decimal(f"{px_val:.4f}")
            db.add(
                DailyBar(
                    security_id=sec.security_id,
                    symbol=sym,
                    trade_date=d,
                    open_raw=px_d,
                    high_raw=px_d,
                    low_raw=px_d,
                    close_raw=px_d,
                    adjusted_close=px_d,
                    volume=3_000_000 + idx_s * 200_000,
                    adjustment_method="SPLIT_ADJUSTED",
                    source_name="mock_qlib_wf",
                )
            )
    db.commit()

    ds = build_research_dataset(db, name="qlib_wf_ds", symbols=syms, settings=cfg)
    exp = run_model_experiment(
        db=db,
        dataset_id=ds.dataset_id,
        name="Qlib DataHandlerLP + Walk-Forward Test",
        model_type="lightgbm",
        engine="auto",
        features=["momentum_20d", "reversal_5d", "volatility_20d", "dollar_volume_20d"],
        train_start=bdays[22],
        train_end=bdays[95],
        valid_start=bdays[96],
        valid_end=bdays[130],
        test_start=bdays[131],
        test_end=bdays[212],
        horizon_days=5,
        purge_days=5,
        embargo_days=2,
        parameters={"walk_forward": True, "rolling_step_days": 25, "n_estimators": 40},
        settings=cfg,
    )
    assert exp.status == "SUCCEEDED"
    assert exp.metrics["split_audit"]["leakage_free"] is True
    if Path(cfg.qlib_python_exe).exists():
        assert exp.engine == "qlib"
        assert "DatasetH+DataHandlerLP" in (exp.metrics["worker_runtime"]["qlib_pipeline"] or "")
        assert exp.metrics["worker_runtime"]["walk_forward_folds"] >= 2
    else:
        assert exp.metrics["split_audit"]["walk_forward_folds"] >= 2

