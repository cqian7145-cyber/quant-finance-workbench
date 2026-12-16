from __future__ import annotations

import math
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from sqlalchemy.orm import Session

from adapters.fred.vintage import filter_macro_point_in_time
from app.core.config import Settings
from app.core.errors import AquilaError
from app.db.session import DatabaseRuntime, initialize_database
from app.models.entities import DailyBar, FinancialFact, Portfolio, Security
from app.services.backtest_engine import compute_return_risk_metrics, run_backtest
from app.services.data_pipeline import build_research_dataset
from app.services.factor_engine import compute_all_factors_dataframe
from app.services.model_engine import apply_purged_embargo_split
from app.services.portfolio_ledger import rebuild_portfolio_ledger, record_simulated_transaction
from app.services.seed_catalog import seed_reference_catalog


@pytest.fixture()
def isolated_db(tmp_path: Path) -> tuple[Session, Settings]:
    db_file = tmp_path / "test_quant.sqlite3"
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


def test_01_known_price_sequence_returns_and_02_volatility_drawdown() -> None:
    # Prices: 100 -> 110 (+10%) -> 99 (-10%) -> 108.9 (+10%) -> 108.9 (0%)
    prices = np.array([100.0, 110.0, 99.0, 108.9, 108.9])
    rets = (prices[1:] / prices[:-1]) - 1.0
    expected_rets = np.array([0.10, -0.10, 0.10, 0.0])
    np.testing.assert_allclose(rets, expected_rets, atol=1e-9)

    bench = np.zeros_like(rets)
    turn = np.array([0.5, 0.0, 0.1, 0.0])
    m = compute_return_risk_metrics(rets, bench, turn)

    # Cumulative return = 108.9 / 100 - 1 = +0.089
    assert math.isclose(m["cumulative_return"], 0.089, abs_tol=1e-6)
    # Peak after r0 is 1.10; trough after r1 is 0.99 -> drawdown = (0.99 / 1.10) - 1 = -0.10 (-10%)
    assert math.isclose(m["max_drawdown"], -0.10, abs_tol=1e-6)
    assert m["max_drawdown_duration_days"] == 3.0
    expected_vol = float(np.std(expected_rets, ddof=1) * math.sqrt(252.0))
    assert math.isclose(m["annualized_volatility"], expected_vol, abs_tol=1e-5)


def test_03_hand_calculated_factors_and_07_missing_holiday_calendar(
    isolated_db: tuple[Session, Settings],
) -> None:
    """
    Mock test fixture (clearly labeled): deterministic geometric price ramp across business days
    with a simulated market holiday gap to verify trailing factor math & calendar gap handling.
    """
    db, cfg = isolated_db
    msft = db.query(Security).filter_by(canonical_symbol="MSFT").one()

    # Generate 26 trading days, deliberately skipping index 10 to simulate an exchange holiday
    all_bdays = pd.bdate_range("2024-01-02", periods=27).date.tolist()
    trading_days = [d for idx, d in enumerate(all_bdays) if idx != 10]  # 26 trading sessions

    for i, d in enumerate(trading_days):
        px = Decimal(f"{100.0 * (1.01 ** i):.6f}")
        db.add(
            DailyBar(
                security_id=msft.security_id,
                symbol="MSFT",
                trade_date=d,
                open_raw=px,
                high_raw=px,
                low_raw=px,
                close_raw=px,
                adjusted_close=px,
                volume=1_000_000,
                adjustment_method="SPLIT_ADJUSTED",
                source_name="mock_quant_test",
            )
        )
    db.commit()

    ds = build_research_dataset(db, name="mock_factor_check", symbols=["MSFT"], settings=cfg)
    panel = compute_all_factors_dataframe(db, ds, horizon_days=5, settings=cfg)

    last_row = panel.iloc[-1]
    # Constant +1% per trading session:
    # 20-trading-day momentum = 1.01^20 - 1
    assert math.isclose(float(last_row["momentum_20d"]), (1.01**20) - 1.0, rel_tol=1e-5)
    # 5-trading-day reversal = -(1.01^5 - 1)
    assert math.isclose(float(last_row["reversal_5d"]), -((1.01**5) - 1.0), rel_tol=1e-5)
    # Constant 1% daily return has 0 sample variance -> volatility_20d == 0.0
    assert math.isclose(float(last_row["volatility_20d"]), 0.0, abs_tol=1e-7)


def test_04_point_in_time_filing_disclosure_and_macro_vintage_filter(
    isolated_db: tuple[Session, Settings],
) -> None:
    """
    Verifies Section 6.1 PIT example:
    Fiscal quarter ends Sept 30 (2024-09-30), 10-Q filed Nov 5 (2024-11-05).
    An October decision date MUST NOT see Q3 data; Nov 6 MUST see Q3 data.
    """
    db, cfg = isolated_db
    aapl = db.query(Security).filter_by(canonical_symbol="AAPL").one()

    # Q2 ended 2024-06-30, filed 2024-08-02 ( equity = $60B, net_income = $20B quarterly -> $80B ann )
    db.add_all(
        [
            FinancialFact(
                security_id=aapl.security_id,
                taxonomy="us-gaap",
                concept="StockholdersEquity",
                canonical_metric="stockholders_equity",
                statement_type="BALANCE_SHEET",
                unit="USD",
                value=Decimal("60000000000"),
                period_end=date(2024, 6, 30),
                available_at=datetime(2024, 8, 2, 21, 0, tzinfo=timezone.utc),
                source_url="https://data.sec.gov/mock/q2",
            ),
            FinancialFact(
                security_id=aapl.security_id,
                taxonomy="us-gaap",
                concept="NetIncomeLoss",
                canonical_metric="net_income",
                statement_type="INCOME_STATEMENT",
                unit="USD",
                value=Decimal("15000000000"),  # $15B quarterly -> $60B annualized -> ROE = 1.0
                period_start=date(2024, 4, 1),
                period_end=date(2024, 6, 30),
                available_at=datetime(2024, 8, 2, 21, 0, tzinfo=timezone.utc),
                source_url="https://data.sec.gov/mock/q2",
            ),
            # Q3 ended 2024-09-30, NOT filed until 2024-11-05! (NetIncome jumps to $30B quarterly -> $120B ann -> ROE = 2.0)
            FinancialFact(
                security_id=aapl.security_id,
                taxonomy="us-gaap",
                concept="NetIncomeLoss",
                canonical_metric="net_income",
                statement_type="INCOME_STATEMENT",
                unit="USD",
                value=Decimal("30000000000"),
                period_start=date(2024, 7, 1),
                period_end=date(2024, 9, 30),
                available_at=datetime(2024, 11, 5, 21, 30, tzinfo=timezone.utc),
                source_url="https://data.sec.gov/mock/q3",
            ),
        ]
    )
    for d in [date(2024, 10, 15), date(2024, 11, 6)]:
        db.add(
            DailyBar(
                security_id=aapl.security_id,
                symbol="AAPL",
                trade_date=d,
                open_raw=Decimal("200"),
                high_raw=Decimal("202"),
                low_raw=Decimal("199"),
                close_raw=Decimal("200"),
                adjusted_close=Decimal("200"),
                volume=500_000,
                adjustment_method="SPLIT_ADJUSTED",
                source_name="mock_pit_test",
            )
        )
    db.commit()

    ds = build_research_dataset(db, name="mock_pit_ds", symbols=["AAPL"], settings=cfg)
    panel = compute_all_factors_dataframe(db, ds, horizon_days=1, settings=cfg)
    oct_row = panel[panel["trade_date"] == date(2024, 10, 15)].iloc[0]
    nov_row = panel[panel["trade_date"] == date(2024, 11, 6)].iloc[0]

    # On Oct 15, Q3 (period_end Sept 30) is NOT yet filed -> must still reflect Q2 ROE = 1.0!
    assert math.isclose(float(oct_row["roe_pit"]), 1.0, rel_tol=1e-5)
    # On Nov 6 (after Nov 5 filing), Q3 is available -> ROE updates to 2.0!
    assert math.isclose(float(nov_row["roe_pit"]), 2.0, rel_tol=1e-5)

    # Also verify ALFRED macro vintage PIT filter (2026 revision must not leak into 2018)
    macro_vintages = [
        {"observation_date": date(2018, 3, 31), "vintage_date": date(2018, 4, 27), "value": 2.3},
        {"observation_date": date(2018, 3, 31), "vintage_date": date(2026, 7, 30), "value": 3.1},
    ]
    pit_2018 = filter_macro_point_in_time(macro_vintages, decision_date=date(2018, 6, 1))
    assert len(pit_2018) == 1 and pit_2018[0]["value"] == 2.3


def test_05_stock_split_and_06_cash_dividend_portfolio_accounting(
    isolated_db: tuple[Session, Settings],
) -> None:
    db, _ = isolated_db
    p = Portfolio(name="Split & Dividend Test Ledger", initial_cash=Decimal("10000.00"), base_currency="USD")
    db.add(p)
    db.commit()

    # Buy 10 shares of NVDA @ $400 + $10 fee -> cost basis = $4,010, cash = $5,990
    record_simulated_transaction(
        db, p.portfolio_id, "BUY", date(2024, 5, 1), symbol="NVDA", quantity=10, price=400.0, fees=10.0
    )
    # 4-for-1 stock split -> 40 shares, avg_cost = $100.25, cost_basis invariant at $4,010!
    record_simulated_transaction(
        db, p.portfolio_id, "SPLIT", date(2024, 6, 10), symbol="NVDA", split_ratio=4.0
    )
    # $40 cash dividend -> cash increases to $6,030
    record_simulated_transaction(
        db, p.portfolio_id, "DIVIDEND", date(2024, 6, 28), symbol="NVDA", cash_amount=40.0
    )

    state = rebuild_portfolio_ledger(db, p.portfolio_id)
    assert math.isclose(state["cash_balance"], 6030.0, abs_tol=1e-2)
    assert math.isclose(state["dividend_income"], 40.0, abs_tol=1e-2)
    pos = state["positions"][0]
    assert math.isclose(pos["quantity"], 40.0, abs_tol=1e-6)
    assert math.isclose(pos["cost_basis"], 4010.0, abs_tol=1e-2)
    assert math.isclose(pos["average_cost"], 100.25, abs_tol=1e-2)


def test_08_next_open_execution_and_09_transaction_cost_drag(
    isolated_db: tuple[Session, Settings],
) -> None:
    db, cfg = isolated_db
    for sym, drift in [("MSFT", 1.004), ("AAPL", 1.001), ("SPY", 1.002)]:
        sec = db.query(Security).filter_by(canonical_symbol=sym).one()
        for i, d in enumerate(pd.bdate_range("2024-01-02", periods=35).date):
            close_p = Decimal(f"{100.0 * (drift ** i):.4f}")
            # Distinct open price (open = close * 1.01) to prove fills use Open_{t+1}, not Close_t!
            open_p = Decimal(f"{float(close_p) * 1.01:.4f}")
            db.add(
                DailyBar(
                    security_id=sec.security_id,
                    symbol=sym,
                    trade_date=d,
                    open_raw=open_p,
                    high_raw=open_p,
                    low_raw=close_p,
                    close_raw=close_p,
                    adjusted_close=close_p,
                    volume=1_000_000,
                    adjustment_method="SPLIT_ADJUSTED",
                    source_name="mock_bt_test",
                )
            )
    db.commit()

    ds = build_research_dataset(db, name="mock_bt_ds", symbols=["MSFT", "AAPL", "SPY"], settings=cfg)

    # Reject unsafe same-bar close execution rule
    with pytest.raises(AquilaError) as exc_info:
        run_backtest(db, dataset_id=ds.dataset_id, execution_rule="same_close", settings=cfg)
    assert exc_info.value.code == "UNSAFE_EXECUTION_RULE"

    bt_zero_cost = run_backtest(
        db,
        dataset_id=ds.dataset_id,
        factor_id="momentum_20d",
        top_k=1,
        commission_bps=0.0,
        slippage_bps=0.0,
        rebalance_frequency="DAILY",
        settings=cfg,
    )
    bt_with_cost = run_backtest(
        db,
        dataset_id=ds.dataset_id,
        factor_id="momentum_20d",
        top_k=1,
        commission_bps=25.0,
        slippage_bps=25.0,
        rebalance_frequency="DAILY",
        settings=cfg,
    )

    m0 = bt_zero_cost.summary_json["metrics"]
    m1 = bt_with_cost.summary_json["metrics"]
    assert m1["total_transaction_cost_usd"] > 0
    assert m1["cumulative_return"] < m0["cumulative_return"]


def test_10_purge_and_embargo_overlapping_label_isolation() -> None:
    dates = pd.bdate_range("2024-01-02", periods=60).date.tolist()
    panel = pd.DataFrame(
        {
            "symbol": ["MSFT"] * 60,
            "trade_date": dates,
            "f1": np.linspace(0, 1, 60),
            "fwd_ret_5d": np.zeros(60),
        }
    )

    # Non-chronological split must raise CHRONOLOGICAL_SPLIT_VIOLATION
    with pytest.raises(AquilaError):
        apply_purged_embargo_split(
            panel,
            train_start=dates[0],
            train_end=dates[25],
            valid_start=dates[20],  # overlaps train!
            valid_end=dates[40],
            test_start=dates[41],
            test_end=dates[59],
            horizon_days=5,
        )

    tr, va, te, audit = apply_purged_embargo_split(
        panel,
        train_start=dates[0],
        train_end=dates[24],
        valid_start=dates[25],
        valid_end=dates[44],
        test_start=dates[45],
        test_end=dates[59],
        horizon_days=5,
        purge_days=5,
        embargo_days=2,
    )
    assert audit["purged_train_rows"] == 5
    assert tr["trade_date"].max() == dates[19]  # 5 trading days before valid_start (dates[25])!
    assert va["trade_date"].min() == dates[27]  # 2 embargo days after valid_start!
    assert te["trade_date"].min() == dates[47]  # 2 embargo days after test_start!
