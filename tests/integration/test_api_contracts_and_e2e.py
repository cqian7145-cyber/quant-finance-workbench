from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import db_runtime, initialize_database
from app.main import app
from app.models.entities import Job
from app.services.job_manager import job_manager
from app.services.seed_catalog import seed_reference_catalog


def test_api_health_historical_symbol_resolution_screener_and_job_recovery(tmp_path: Path) -> None:
    db_file = tmp_path / "api_integration.sqlite3"
    cfg = Settings(
        DATABASE_URL=f"sqlite:///{db_file.as_posix()}",
        DATA_ROOT=str(tmp_path / "data"),
    )
    eng = db_runtime.configure(url=f"sqlite:///{db_file.as_posix()}", settings=cfg)
    initialize_database(eng)
    assert db_runtime.session_factory is not None
    with db_runtime.session_factory() as s:
        seed_reference_catalog(s)
        # Insert a stale RUNNING job to test crash recovery
        stale_job = Job(
            job_type="BACKTEST",
            status="RUNNING",
            progress=40,
            heartbeat_at=datetime.now(timezone.utc) - timedelta(hours=2),
        )
        s.add(stale_job)
        s.commit()
        recovered = job_manager.recover_stale_jobs(s, stale_after_seconds=60)
        assert recovered == 1

    client = TestClient(app)

    # 1) Health endpoint
    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "ok"
    assert body["market_session"]["live_trading_enabled"] is False
    assert body["counts"]["securities"] >= 54

    # 2) Dashboard never fabricates prices when daily_bars table is empty
    r_dash = client.get("/api/v1/dashboard")
    assert r_dash.status_code == 200
    wl = r_dash.json()["watchlist"]
    assert len(wl) > 0
    assert wl[0]["latest_close"] is None
    assert wl[0]["delay_status"] == "NO_DATA"

    # 3) Historical ticker resolution: searching or querying 'FB' resolves to META!
    r_fb = client.get("/api/v1/companies/FB")
    assert r_fb.status_code == 200
    assert r_fb.json()["canonical_symbol"] == "META"

    # 4) Whitelisted Screener execution + SQL injection rejection over HTTP
    r_scr_bad = client.post(
        "/api/v1/screeners",
        json={"rules": [{"field": "raw_sql", "operator": "eq", "value": "1=1"}]},
    )
    assert r_scr_bad.status_code == 400
    assert r_scr_bad.json()["error"]["code"] == "SCREENER_FIELD_NOT_ALLOWED"

    # 5) Simulated Portfolio & GnuCash CSV export
    r_ports = client.get("/api/v1/portfolios")
    assert r_ports.status_code == 200
    pid = r_ports.json()["portfolios"][0]["portfolio_id"]

    r_tx = client.post(
        f"/api/v1/portfolios/{pid}/transactions",
        json={
            "transaction_type": "BUY",
            "trade_date": "2025-03-03",
            "symbol": "MSFT",
            "quantity": 10,
            "price": 400.0,
            "fees": 1.5,
            "note": "Integration test virtual buy",
        },
    )
    assert r_tx.status_code == 200
    assert r_tx.json()["simulation"] is True
    assert r_tx.json()["cash_balance"] == 95998.5

    r_csv = client.get(f"/api/v1/portfolios/{pid}/export/gnucash")
    assert r_csv.status_code == 200
    assert "Assets:SimInvestments" in r_csv.text
    eng.dispose()
