from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import pandas as pd
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.db.session import db_runtime, initialize_database
from app.main import app
from app.models.entities import DailyBar, Filing, FinancialFact, MacroObservation, Security
from app.services.seed_catalog import seed_reference_catalog


def test_appendix_b_ten_point_workstation_loop_e2e(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """
    End-to-end verification of all 10 Appendix B workstation closure criteria over FastAPI HTTP endpoints
    (using clearly labeled mock test fixtures in an isolated temporary database + Obsidian vault).
    """
    db_file = tmp_path / "e2e_aquila.sqlite3"
    data_dir = tmp_path / "data"
    mock_vault = tmp_path / "MockObsidianVault"
    (mock_vault / "10-企业研究").mkdir(parents=True)
    (mock_vault / "10-企业研究" / "dcf_note.md").write_text(
        "# MSFT Valuation Moat\nEnterprise cloud switching costs support ROIC.",
        encoding="utf-8",
    )

    test_settings = Settings(
        DATABASE_URL=f"sqlite:///{db_file.as_posix()}",
        DATA_ROOT=str(data_dir),
        OBSIDIAN_VAULT_PATH=str(mock_vault),
    )
    get_settings.cache_clear()
    monkeypatch.setattr("app.api.v1.router.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.data_pipeline.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.factor_engine.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.model_engine.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.backtest_engine.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.services.ai_research.get_settings", lambda: test_settings)

    eng = db_runtime.configure(url=f"sqlite:///{db_file.as_posix()}", settings=test_settings)
    initialize_database(eng)
    assert db_runtime.session_factory is not None

    with db_runtime.session_factory() as db:
        seed_reference_catalog(db)
        syms = ["MSFT", "AAPL", "NVDA", "AMZN", "SPY"]
        bdays = pd.bdate_range("2023-01-03", periods=160).date.tolist()
        for idx_s, sym in enumerate(syms):
            sec = db.query(Security).filter_by(canonical_symbol=sym).one()
            drift = 1.0012 + (idx_s * 0.0003)
            for t_i, d in enumerate(bdays):
                px = Decimal(f"{100.0 * (drift ** t_i):.4f}")
                op = Decimal(f"{float(px) * 0.999:.4f}")
                hi = Decimal(f"{float(px) * 1.005:.4f}")
                lo = Decimal(f"{float(px) * 0.995:.4f}")
                db.add(
                    DailyBar(
                        security_id=sec.security_id,
                        symbol=sym,
                        trade_date=d,
                        open_raw=op,
                        high_raw=hi,
                        low_raw=lo,
                        close_raw=px,
                        adjusted_close=px,
                        volume=2_000_000 + t_i * 1000,
                        adjustment_method="SPLIT_ADJUSTED",
                        source_name="mock_e2e_feed",
                    )
                )
            if sec.asset_type == "COMMON_STOCK":
                fl = Filing(
                    security_id=sec.security_id,
                    cik=sec.cik or "0000789019",
                    accession_no=f"0000-23-000{idx_s}",
                    form_type="10-K",
                    report_date=date(2023, 3, 31),
                    filing_date=date(2023, 5, 1),
                    accepted_at=datetime(2023, 5, 1, 20, 30, tzinfo=timezone.utc),
                    filing_url=f"https://www.sec.gov/Archives/mock/{sym}/10k.htm",
                )
                db.add(fl)
                db.flush()
                db.add_all(
                    [
                        FinancialFact(
                            security_id=sec.security_id,
                            filing_id=fl.filing_id,
                            concept="Revenues",
                            canonical_metric="revenue",
                            statement_type="INCOME_STATEMENT",
                            unit="USD",
                            value=Decimal("211915000000"),
                            period_start=date(2022, 4, 1),
                            period_end=date(2023, 3, 31),
                            available_at=datetime(2023, 5, 1, 20, 30, tzinfo=timezone.utc),
                            accession_no=fl.accession_no,
                            source_url=fl.filing_url,
                        ),
                        FinancialFact(
                            security_id=sec.security_id,
                            filing_id=fl.filing_id,
                            concept="NetIncomeLoss",
                            canonical_metric="net_income",
                            statement_type="INCOME_STATEMENT",
                            unit="USD",
                            value=Decimal(str(50_000_000_000 + idx_s * 5_000_000_000)),
                            period_start=date(2022, 4, 1),
                            period_end=date(2023, 3, 31),
                            available_at=datetime(2023, 5, 1, 20, 30, tzinfo=timezone.utc),
                            accession_no=fl.accession_no,
                            source_url=fl.filing_url,
                        ),
                        FinancialFact(
                            security_id=sec.security_id,
                            filing_id=fl.filing_id,
                            concept="StockholdersEquity",
                            canonical_metric="stockholders_equity",
                            statement_type="BALANCE_SHEET",
                            unit="USD",
                            value=Decimal("206223000000"),
                            period_end=date(2023, 3, 31),
                            available_at=datetime(2023, 5, 1, 20, 30, tzinfo=timezone.utc),
                            accession_no=fl.accession_no,
                            source_url=fl.filing_url,
                        ),
                    ]
                )

        db.add_all(
            [
                MacroObservation(
                    series_id="DFF",
                    series_title="Federal Funds Effective Rate",
                    observation_date=date(2023, 6, 1),
                    value=Decimal("5.08"),
                    unit="Percent",
                    vintage_date=date(2023, 6, 2),
                    source_url="https://fred.stlouisfed.org/series/DFF",
                ),
                MacroObservation(
                    series_id="DGS10",
                    series_title="10-Year Treasury Constant Maturity",
                    observation_date=date(2023, 6, 1),
                    value=Decimal("3.61"),
                    unit="Percent",
                    vintage_date=date(2023, 6, 2),
                    source_url="https://fred.stlouisfed.org/series/DGS10",
                ),
            ]
        )
        db.commit()

    client = TestClient(app)

    # Criterion 1 & 2: Company identity, SEC filings, historical bars & PIT available_at traceability
    c_res = client.get("/api/v1/companies/MSFT")
    assert c_res.status_code == 200 and c_res.json()["cik"] == "0000789019"
    fin_res = client.get("/api/v1/companies/MSFT/financials")
    assert fin_res.status_code == 200
    inc_row = fin_res.json()["statements"]["INCOME_STATEMENT"][0]
    assert inc_row["period_end"] == "2023-03-31"
    assert inc_row["available_at"].startswith("2023-05-01")

    # Criterion 3: Build versioned Gold dataset + DuckDB scan
    ds_res = client.post("/api/v1/datasets", json={"name": "e2e_gold", "symbols": syms})
    assert ds_res.status_code == 200
    ds_id = ds_res.json()["dataset_id"]
    duck_res = client.get(f"/api/v1/datasets/{ds_id}/summary")
    assert duck_res.status_code == 200 and len(duck_res.json()["duckdb_symbol_summary"]) == 5

    # Criterion 4 & 5: Factor IC/quantiles + Reproducible ML/Qlib Experiment
    fe_res = client.post(
        "/api/v1/factors/momentum_20d/evaluate",
        json={"dataset_id": ds_id, "horizon_days": 5, "quantiles": 3},
    )
    assert fe_res.status_code == 200 and fe_res.json()["sample_count"] > 0

    exp_res = client.post(
        "/api/v1/experiments",
        json={
            "dataset_id": ds_id,
            "name": "E2E Ridge Baseline",
            "model_type": "ridge",
            "engine": "aquila-ml",
            "features": ["momentum_20d", "reversal_5d", "volatility_20d", "roe_pit"],
            "horizon_days": 3,
            "train_start": bdays[25].isoformat(),
            "train_end": bdays[85].isoformat(),
            "valid_start": bdays[86].isoformat(),
            "valid_end": bdays[118].isoformat(),
            "test_start": bdays[119].isoformat(),
            "test_end": bdays[158].isoformat(),
            "purge_days": 3,
            "embargo_days": 1,
        },
    )
    assert exp_res.status_code == 200
    exp_id = exp_res.json()["experiment"]["experiment_id"]

    # Criterion 6: Cost-aware next_open historical backtest
    bt_res = client.post(
        "/api/v1/backtests",
        json={
            "name": "E2E OOS Backtest",
            "dataset_id": ds_id,
            "experiment_id": exp_id,
            "top_k": 2,
            "commission_bps": 5.0,
            "slippage_bps": 5.0,
            "rebalance_frequency": "WEEKLY",
            "execution_rule": "next_open",
        },
    )
    assert bt_res.status_code == 200
    assert bt_res.json()["backtest"]["execution_rule"] == "next_open"

    # Criterion 7: Virtual portfolio rebuild
    ports = client.get("/api/v1/portfolios").json()["portfolios"]
    p_id = ports[0]["portfolio_id"]
    p_after = client.post(
        f"/api/v1/portfolios/{p_id}/transactions",
        json={"transaction_type": "BUY", "trade_date": "2023-07-10", "symbol": "MSFT", "quantity": 5, "price": 120.0, "fees": 1.0},
    )
    assert p_after.status_code == 200 and p_after.json()["positions"][0]["quantity"] == 5.0

    # Criterion 8 & 9: AI read-only research brief with evidence IDs -> Human review -> Obsidian export & RAG search
    ai_res = client.post(
        "/api/v1/research/runs",
        json={"symbol": "MSFT", "question": "Evaluate MSFT fundamentals and macro rate backdrop."},
    )
    assert ai_res.status_code == 200
    rep = ai_res.json()["report"]
    assert len(rep["evidence"]) >= 4
    rep_id = rep["report_id"]

    rev_res = client.post(f"/api/v1/reports/{rep_id}/review", json={"status": "APPROVED"})
    assert rev_res.status_code == 200 and rev_res.json()["status"] == "APPROVED"

    obs_res = client.post(
        f"/api/v1/reports/{rep_id}/export-obsidian",
        json={"subfolder": "10-企业研究/AQUILA-Reports", "overwrite": False},
    )
    assert obs_res.status_code == 200 and Path(obs_res.json()["obsidian_path"]).exists()

    rag_res = client.get("/api/v1/knowledge/search?q=MSFT")
    assert rag_res.status_code == 200

    # Criterion 10: Uningested symbol returns honest EMPTY status, never fabricated prices
    empty_bars = client.get("/api/v1/market/bars/ORCL")
    assert empty_bars.status_code == 200
    assert empty_bars.json()["status"] == "EMPTY" and empty_bars.json()["bars"] == []
    eng.dispose()
