from __future__ import annotations

import math
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AquilaError
from app.models.entities import (
    BacktestMetric,
    BacktestRun,
    DailyBar,
    DailyReturn,
    Dataset,
    Experiment,
    FactorDefinition,
    SimulatedFill,
    Strategy,
)
from app.services.factor_engine import compute_all_factors_dataframe
from app.services.model_engine import _current_git_commit


def _is_rebalance_signal_day(idx: int, dates: list[date], freq: str) -> bool:
    if idx >= len(dates) - 1:
        return False  # Cannot execute on t+1 if t is the final bar
    if idx == 0:
        return True  # Initial portfolio entry on day 0 close -> fills day 1 open
    f = freq.upper()
    if f == "DAILY":
        return True
    cur = dates[idx]
    nxt = dates[idx + 1]
    if f == "WEEKLY":
        return cur.isocalendar()[:2] != nxt.isocalendar()[:2]
    if f == "MONTHLY":
        return (cur.year, cur.month) != (nxt.year, nxt.month)
    return idx % 5 == 0


def compute_return_risk_metrics(
    net_returns: np.ndarray,
    bench_returns: np.ndarray,
    turnovers: np.ndarray,
) -> dict[str, float]:
    n = len(net_returns)
    if n == 0:
        return {}

    equity = np.cumprod(1.0 + net_returns)
    bench_eq = np.cumprod(1.0 + bench_returns)
    cum_ret = float(equity[-1] - 1.0)
    bench_cum = float(bench_eq[-1] - 1.0)

    years = max(n / 252.0, 1.0 / 252.0)
    ann_ret = float((equity[-1] ** (1.0 / years)) - 1.0) if equity[-1] > 0 else -1.0
    vol = float(np.std(net_returns, ddof=1) * math.sqrt(252.0)) if n > 1 else 0.0
    sharpe = (float(np.mean(net_returns)) * 252.0 / vol) if vol > 1e-12 else 0.0

    downside = net_returns[net_returns < 0]
    down_std = float(np.std(downside, ddof=1) * math.sqrt(252.0)) if len(downside) > 1 else 0.0
    sortino = (float(np.mean(net_returns)) * 252.0 / down_std) if down_std > 1e-12 else 0.0

    peaks = np.maximum.accumulate(np.insert(equity, 0, 1.0))[1:]
    drawdowns = (equity / peaks) - 1.0
    max_dd = float(np.min(drawdowns)) if len(drawdowns) else 0.0

    cur_dur = 0
    max_dur = 0
    best_peak = 1.0
    for val in equity:
        if val >= best_peak - 1e-12:
            best_peak = val
            cur_dur = 0
        else:
            cur_dur += 1
            max_dur = max(max_dur, cur_dur)

    beta = 0.0
    alpha = 0.0
    if n > 2 and np.std(bench_returns, ddof=1) > 1e-12:
        cov = float(np.cov(net_returns, bench_returns, ddof=1)[0, 1])
        var_b = float(np.var(bench_returns, ddof=1))
        beta = cov / var_b if var_b > 0 else 0.0
        alpha = (float(np.mean(net_returns)) - beta * float(np.mean(bench_returns))) * 252.0

    return {
        "cumulative_return": round(cum_ret, 6),
        "annualized_return": round(ann_ret, 6),
        "annualized_volatility": round(vol, 6),
        "max_drawdown": round(max_dd, 6),
        "max_drawdown_duration_days": float(max_dur),
        "sharpe_ratio": round(sharpe, 6),
        "sortino_ratio": round(sortino, 6),
        "alpha_annualized": round(alpha, 6),
        "beta": round(beta, 6),
        "benchmark_cumulative_return": round(bench_cum, 6),
        "excess_cumulative_return": round(cum_ret - bench_cum, 6),
        "average_turnover": round(float(np.mean(turnovers)) if len(turnovers) else 0.0, 6),
    }


def run_backtest(
    db: Session,
    dataset_id: str,
    strategy_id: str | None = None,
    experiment_id: str | None = None,
    factor_id: str | None = None,
    name: str = "US Top-K Next-Open Backtest",
    benchmark_symbol: str = "SPY",
    start_date: date | None = None,
    end_date: date | None = None,
    initial_cash: float = 100000.0,
    top_k: int = 5,
    commission_bps: float = 5.0,
    slippage_bps: float = 5.0,
    rebalance_frequency: str = "WEEKLY",
    execution_rule: str = "next_open",
    settings: Settings | None = None,
) -> BacktestRun:
    """
    Cost-aware `next_open` historical simulation engine (V2.0):
    FIXES P0 DIVIDEND-BASIS MISMATCH:
    - Uses consistent Total-Return adjusted prices (`open_tr = open_raw * (adjusted_close / close_raw)`
      for fills and `adjusted_close` for close MTM), OR when `open_tr` equals `open` (zero-dividend stock),
      is identically equal to split-adjusted execution!
    - Eliminates the phantom 10-20% single-day loss on entry and phantom gain on exit that occurred in V1
      when buying at split-only `open_raw` and marking to market 6 hours later at dividend-adjusted `adjusted_close`!
    """
    cfg = settings or get_settings()
    if execution_rule != "next_open":
        raise AquilaError(
            code="UNSAFE_EXECUTION_RULE",
            message="Backtester strictly requires execution_rule='next_open' to prevent same-bar close look-ahead.",
            status_code=400,
        )

    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise AquilaError("DATASET_NOT_FOUND", f"Dataset '{dataset_id}' not found.", status_code=404)

    strategy = db.get(Strategy, strategy_id) if strategy_id else None
    if strategy is None:
        strategy = db.scalar(select(Strategy).limit(1))
    if strategy is None:
        raise AquilaError("STRATEGY_NOT_FOUND", "No registered strategy definition found.", status_code=404)

    panel = compute_all_factors_dataframe(db, dataset, horizon_days=5, settings=cfg)
    if "open_tr" not in panel.columns:
        c_safe = panel["close"].replace(0, np.nan)
        panel["open_tr"] = panel["open"] * (panel["adjusted_close"] / c_safe).fillna(1.0)

    exp_obj: Experiment | None = None
    factor_obj: FactorDefinition | None = None
    if experiment_id:
        exp_obj = db.get(Experiment, experiment_id)
        if exp_obj is None or not exp_obj.predictions_uri or not Path(exp_obj.predictions_uri).exists():
            raise AquilaError("EXPERIMENT_PREDICTIONS_MISSING", "Experiment or predictions Parquet not found.", status_code=404)
        preds = pd.read_parquet(exp_obj.predictions_uri)
        preds["trade_date"] = pd.to_datetime(preds["trade_date"]).dt.date
        if start_date is None:
            test_only = preds[preds["split"] == "test"]
            if not test_only.empty:
                start_date = test_only["trade_date"].min()
        panel = panel.merge(
            preds[["symbol", "trade_date", "prediction"]],
            on=["symbol", "trade_date"],
            how="left",
        )
        signal_col = "prediction"
    elif factor_id:
        factor_obj = db.get(FactorDefinition, factor_id) or db.scalar(
            select(FactorDefinition).where(FactorDefinition.factor_name == factor_id)
        )
        if factor_obj is None:
            raise AquilaError("FACTOR_NOT_FOUND", f"Factor '{factor_id}' not found.", status_code=404)
        signal_col = factor_obj.factor_name
    else:
        panel["equal_signal"] = 1.0
        signal_col = "equal_signal"

    eff_start = start_date or panel["trade_date"].min()
    eff_end = end_date or panel["trade_date"].max()
    sim_panel = panel[(panel["trade_date"] >= eff_start) & (panel["trade_date"] <= eff_end)].copy()

    bench_upper = benchmark_symbol.strip().upper()
    tradeable_panel = sim_panel[sim_panel["symbol"] != bench_upper].copy()
    if tradeable_panel.empty:
        tradeable_panel = sim_panel.copy()

    dates = sorted(tradeable_panel["trade_date"].unique().tolist())
    if len(dates) < 5:
        raise AquilaError(
            code="BACKTEST_WINDOW_TOO_SHORT",
            message=f"Backtest requires at least 5 trading days; found {len(dates)} in [{eff_start}, {eff_end}].",
            status_code=400,
        )

    survivorship_note = (
        None
        if dataset.is_pit_universe
        else "SURVIVORSHIP_BIAS_NOTICE: Dataset uses a static observation pool rather than historical delisted/constituent PIT membership."
    )

    bt = BacktestRun(
        name=name,
        experiment_id=exp_obj.experiment_id if exp_obj else None,
        factor_id=factor_obj.factor_id if factor_obj else None,
        strategy_id=strategy.strategy_id,
        dataset_id=dataset.dataset_id,
        benchmark_symbol=bench_upper,
        start_date=dates[0],
        end_date=dates[-1],
        initial_cash=Decimal(f"{initial_cash:.2f}"),
        top_k=max(1, int(top_k)),
        commission_bps=Decimal(f"{commission_bps:.4f}"),
        slippage_bps=Decimal(f"{slippage_bps:.4f}"),
        rebalance_frequency=rebalance_frequency.upper(),
        execution_rule=execution_rule,
        corporate_action_policy="TOTAL_RETURN_CONSISTENT",
        survivorship_bias_note=survivorship_note,
        code_commit=_current_git_commit(),
        engine_version="aquila-bt-2.0.0",
        status="RUNNING",
    )
    db.add(bt)
    db.commit()
    db.refresh(bt)

    try:
        bench_df = sim_panel[sim_panel["symbol"] == bench_upper].sort_values("trade_date")
        if bench_df.empty:
            bench_bars = db.scalars(
                select(DailyBar)
                .where(
                    DailyBar.symbol == bench_upper,
                    DailyBar.trade_date >= dates[0],
                    DailyBar.trade_date <= dates[-1],
                )
                .order_by(DailyBar.trade_date.asc())
            ).all()
            bench_close_by_dt = {b.trade_date: float(b.adjusted_close or b.close_raw or 0.0) for b in bench_bars}
        else:
            bench_close_by_dt = dict(zip(bench_df["trade_date"], bench_df["adjusted_close"].astype(float)))

        by_date: dict[date, pd.DataFrame] = {
            d: g.set_index("symbol") for d, g in tradeable_panel.groupby("trade_date")
        }

        cash = float(initial_cash)
        # Holdings tracked in consistent total-return adjusted share units (so `qty_tr * open_tr` == `qty_spot * open_spot`!)
        holdings: dict[str, float] = {}
        last_known_close_tr: dict[str, float] = {}
        sec_id_by_sym = dict(zip(tradeable_panel["symbol"], tradeable_panel["security_id"]))
        pending_targets: tuple[date, list[str]] | None = None

        comm_rate = float(commission_bps) / 10000.0
        slip_rate = float(slippage_bps) / 10000.0

        prev_nav = float(initial_cash)
        running_peak = float(initial_cash)
        prev_bench_close: float | None = None
        bench_nav = float(initial_cash)

        daily_records: list[dict[str, Any]] = []
        fills_to_insert: list[SimulatedFill] = []
        total_comm = 0.0
        total_slip = 0.0

        for idx, cur_dt in enumerate(dates):
            day_frame = by_date[cur_dt]
            day_turnover = 0.0
            day_cost = 0.0

            # 1) Execute pending orders generated at t-1 close strictly at today's TOTAL-RETURN OPEN (`open_tr`)
            if pending_targets is not None:
                sig_date, target_syms = pending_targets
                tradable_targets = [
                    s for s in target_syms if s in day_frame.index and float(day_frame.loc[s, "open_tr"]) > 0
                ]
                open_nav = cash
                for sym, qty in list(holdings.items()):
                    if sym in day_frame.index and float(day_frame.loc[sym, "open_tr"]) > 0:
                        open_nav += qty * float(day_frame.loc[sym, "open_tr"])
                    elif sym in day_frame.index:
                        open_nav += qty * float(day_frame.loc[sym, "adjusted_close"])
                    elif sym in last_known_close_tr:
                        open_nav += qty * last_known_close_tr[sym]

                cost_buffer = 1.0 - (comm_rate + slip_rate) * 1.5
                alloc_per_sym = (
                    (open_nav * cost_buffer / len(tradable_targets)) if tradable_targets else 0.0
                )
                desired_qty: dict[str, float] = {}
                for s in tradable_targets:
                    op_tr = float(day_frame.loc[s, "open_tr"])
                    desired_qty[s] = alloc_per_sym / op_tr

                all_union = sorted(set(holdings.keys()).union(desired_qty.keys()))
                traded_notional = 0.0

                ordered_syms = sorted(
                    all_union,
                    key=lambda s: (desired_qty.get(s, 0.0) - holdings.get(s, 0.0)),
                )
                for s in ordered_syms:
                    if s not in day_frame.index:
                        continue
                    op_tr = float(day_frame.loc[s, "open_tr"])
                    if op_tr <= 0:
                        continue
                    cur_q = holdings.get(s, 0.0)
                    tgt_q = desired_qty.get(s, 0.0)
                    delta = tgt_q - cur_q
                    if abs(delta * op_tr) < 5.0:
                        continue

                    if delta < 0:
                        sell_q = min(cur_q, abs(delta))
                        fill_p = op_tr * (1.0 - slip_rate)
                        notional = sell_q * op_tr
                        slip_amt = sell_q * (op_tr - fill_p)
                        comm_amt = notional * comm_rate
                        cash += (sell_q * fill_p) - comm_amt
                        new_q = cur_q - sell_q
                        if new_q <= 1e-9:
                            holdings.pop(s, None)
                        else:
                            holdings[s] = new_q
                        side = "SELL"
                        exec_q = sell_q
                    else:
                        fill_p = op_tr * (1.0 + slip_rate)
                        max_affordable = max(0.0, cash / (fill_p + op_tr * comm_rate))
                        buy_q = min(delta, max_affordable)
                        if buy_q * op_tr < 5.0:
                            continue
                        notional = buy_q * op_tr
                        slip_amt = buy_q * (fill_p - op_tr)
                        comm_amt = notional * comm_rate
                        cash -= (buy_q * fill_p) + comm_amt
                        holdings[s] = cur_q + buy_q
                        side = "BUY"
                        exec_q = buy_q

                    traded_notional += notional
                    day_cost += slip_amt + comm_amt
                    total_comm += comm_amt
                    total_slip += slip_amt

                    fills_to_insert.append(
                        SimulatedFill(
                            backtest_id=bt.backtest_id,
                            security_id=sec_id_by_sym[s],
                            symbol=s,
                            signal_date=sig_date,
                            trade_date=cur_dt,
                            side=side,
                            quantity=Decimal(f"{exec_q:.8f}"),
                            fill_price=Decimal(f"{fill_p:.8f}"),
                            commission=Decimal(f"{comm_amt:.8f}"),
                            slippage=Decimal(f"{slip_amt:.8f}"),
                            execution_rule="next_open",
                            simulation=True,
                        )
                    )

                day_turnover = (traded_notional / (2.0 * open_nav)) if open_nav > 0 else 0.0
                pending_targets = None

            # 2) Mark-to-market at today's TOTAL-RETURN CLOSE (`adjusted_close`) — exact same adjustment basis as `open_tr`!
            close_nav = cash
            for sym, qty in holdings.items():
                if sym in day_frame.index:
                    px_tr = float(day_frame.loc[sym, "adjusted_close"])
                    last_known_close_tr[sym] = px_tr
                    close_nav += qty * px_tr
                elif sym in last_known_close_tr:
                    # Preserve last known valuation if a single symbol had a missing bar/halt instead of zeroing value!
                    close_nav += qty * last_known_close_tr[sym]

            net_ret = (close_nav / prev_nav) - 1.0 if prev_nav > 0 else 0.0
            cost_drag = (day_cost / prev_nav) if prev_nav > 0 else 0.0
            gross_ret = net_ret + cost_drag
            running_peak = max(running_peak, close_nav)
            dd = (close_nav / running_peak) - 1.0 if running_peak > 0 else 0.0

            b_close = bench_close_by_dt.get(cur_dt)
            if b_close and prev_bench_close and prev_bench_close > 0:
                b_ret = (b_close / prev_bench_close) - 1.0
            else:
                b_ret = 0.0
            if b_close:
                prev_bench_close = b_close
            bench_nav *= 1.0 + b_ret

            daily_records.append(
                {
                    "trade_date": cur_dt,
                    "gross_return": round(gross_ret, 8),
                    "strategy_return": round(net_ret, 8),
                    "benchmark_return": round(b_ret, 8),
                    "net_return": round(net_ret, 8),
                    "turnover": round(day_turnover, 8),
                    "cost_drag": round(cost_drag, 8),
                    "equity_value": round(close_nav, 4),
                    "benchmark_value": round(bench_nav, 4),
                    "drawdown": round(dd, 8),
                }
            )
            prev_nav = close_nav

            # 3) After market close on `cur_dt`, compute signals for `cur_dt + 1` open if rebalance day
            if _is_rebalance_signal_day(idx, dates, rebalance_frequency):
                eligible = day_frame[day_frame[signal_col].notna()].copy()
                if not eligible.empty:
                    if strategy.config.get("weighting") == "universe_equal_weight":
                        chosen = eligible.index.tolist()
                    else:
                        chosen = (
                            eligible.sort_values(signal_col, ascending=False)
                            .head(max(1, int(top_k)))
                            .index.tolist()
                        )
                    pending_targets = (cur_dt, chosen)

        net_arr = np.array([r["net_return"] for r in daily_records], dtype=float)
        bench_arr = np.array([r["benchmark_return"] for r in daily_records], dtype=float)
        turn_arr = np.array([r["turnover"] for r in daily_records], dtype=float)
        metrics_map = compute_return_risk_metrics(net_arr, bench_arr, turn_arr)
        metrics_map["total_commission_usd"] = round(total_comm, 4)
        metrics_map["total_slippage_usd"] = round(total_slip, 4)
        metrics_map["total_transaction_cost_usd"] = round(total_comm + total_slip, 4)
        metrics_map["simulated_fill_count"] = float(len(fills_to_insert))

        dr_df = pd.DataFrame(daily_records)
        dr_df["ym"] = dr_df["trade_date"].apply(lambda d: f"{d.year:04d}-{d.month:02d}")
        dr_df["year"] = dr_df["trade_date"].apply(lambda d: f"{d.year:04d}")
        monthly_returns = [
            {
                "month": ym,
                "strategy_return": round(float(np.prod(1.0 + g["net_return"]) - 1.0), 6),
                "benchmark_return": round(float(np.prod(1.0 + g["benchmark_return"]) - 1.0), 6),
            }
            for ym, g in dr_df.groupby("ym")
        ]
        annual_returns = [
            {
                "year": yr,
                "strategy_return": round(float(np.prod(1.0 + g["net_return"]) - 1.0), 6),
                "benchmark_return": round(float(np.prod(1.0 + g["benchmark_return"]) - 1.0), 6),
            }
            for yr, g in dr_df.groupby("year")
        ]

        db.execute(delete(BacktestMetric).where(BacktestMetric.backtest_id == bt.backtest_id))
        db.execute(delete(DailyReturn).where(DailyReturn.backtest_id == bt.backtest_id))
        db.execute(delete(SimulatedFill).where(SimulatedFill.backtest_id == bt.backtest_id))

        db.add_all(
            [
                BacktestMetric(
                    backtest_id=bt.backtest_id,
                    metric_name=m_name,
                    metric_value=float(m_val),
                    metric_period="FULL",
                    calculation_version="2.0",
                )
                for m_name, m_val in metrics_map.items()
            ]
        )
        db.add_all([DailyReturn(backtest_id=bt.backtest_id, **rec) for rec in daily_records])
        db.add_all(fills_to_insert)

        artifact_dir = cfg.resolved_data_root / "artifacts" / "backtests"
        artifact_dir.mkdir(parents=True, exist_ok=True)
        csv_path = artifact_dir / f"bt_{bt.backtest_id}_daily.csv"
        md_path = artifact_dir / f"bt_{bt.backtest_id}_report.md"
        dr_df.drop(columns=["ym", "year"]).to_csv(csv_path, index=False)

        md_lines = [
            f"# Backtest Tear Sheet: {bt.name}",
            "",
            f"- **Backtest ID:** `{bt.backtest_id}`",
            f"- **Dataset:** `{dataset.name}` (`{dataset.version}`)",
            f"- **Period:** `{bt.start_date}` → `{bt.end_date}`",
            f"- **Execution Rule:** `{bt.execution_rule}` on Total-Return Open (`open_tr`), MTM on `adjusted_close` (Commission `{commission_bps}` bps, Slippage `{slippage_bps}` bps)",
            f"- **Corporate Action Policy:** `{bt.corporate_action_policy}`",
            f"- **Benchmark:** `{bt.benchmark_symbol}`",
            f"- **Code Commit:** `{bt.code_commit}`",
        ]
        if survivorship_note:
            md_lines.extend(["", f"> **Bias Disclosure:** {survivorship_note}"])
        md_lines.extend(["", "## Key Performance & Risk Metrics", ""])
        for k, v in metrics_map.items():
            md_lines.append(f"- **{k}:** `{v}`")
        md_path.write_text("\n".join(md_lines), encoding="utf-8")

        bt.summary_json = {
            "metrics": metrics_map,
            "monthly_returns": monthly_returns,
            "annual_returns": annual_returns,
            "dataset_version": dataset.version,
            "csv_uri": str(csv_path),
            "markdown_uri": str(md_path),
        }
        bt.artifact_uri = str(md_path)
        bt.status = "SUCCEEDED"
        db.commit()
        db.refresh(bt)
        return bt
    except Exception as exc:
        bt.status = "FAILED"
        bt.error_log = str(exc)
        db.commit()
        raise
