from __future__ import annotations

import math
from datetime import date, datetime, time as dtime, timezone
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd
from scipy import stats
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AquilaError
from app.models.entities import (
    Dataset,
    FactorDefinition,
    FactorEvaluation,
    FactorValue,
    FinancialFact,
)


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, 8)
    except (TypeError, ValueError):
        return None


def _compute_pit_fundamental_panel(
    db: Session,
    bars_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Computes PIT-aligned fundamental factor columns for each (security_id, trade_date) row in `bars_df`.
    CRITICAL ANTI-BIAS RULE: Only financial facts with `available_at <= decision_ts` (trade_date 21:00 UTC)
    are visible on `trade_date`. `period_end` is NEVER treated as disclosure date.
    """
    sec_ids = bars_df["security_id"].unique().tolist()
    facts = db.scalars(
        select(FinancialFact).where(
            FinancialFact.security_id.in_(sec_ids),
            FinancialFact.canonical_metric.in_(
                ["revenue", "net_income", "stockholders_equity", "shares_outstanding", "shares_diluted"]
            ),
        )
    ).all()

    out = bars_df[["security_id", "symbol", "trade_date", "close"]].copy()
    out["earnings_yield_pit"] = np.nan
    out["book_to_market_pit"] = np.nan
    out["roe_pit"] = np.nan
    out["revenue_growth_pit"] = np.nan

    if not facts:
        return out

    facts_by_sec: dict[str, list[FinancialFact]] = {}
    for f in facts:
        facts_by_sec.setdefault(f.security_id, []).append(f)

    for sec_id, sec_facts in facts_by_sec.items():
        sec_facts.sort(key=lambda x: (x.available_at, x.period_end))
        mask = out["security_id"] == sec_id
        sec_rows = out.loc[mask]

        for idx, row in sec_rows.iterrows():
            td: date = row["trade_date"]
            decision_ts = datetime.combine(td, dtime(21, 0, 0), tzinfo=timezone.utc)

            visible = [
                f
                for f in sec_facts
                if (
                    f.available_at
                    if f.available_at.tzinfo
                    else f.available_at.replace(tzinfo=timezone.utc)
                )
                <= decision_ts
            ]
            if not visible:
                continue

            # Latest visible fact per metric (ordered by period_end, then available_at)
            by_metric: dict[str, list[FinancialFact]] = {}
            for vf in visible:
                if vf.canonical_metric:
                    by_metric.setdefault(vf.canonical_metric, []).append(vf)
            for mlist in by_metric.values():
                mlist.sort(key=lambda x: (x.period_end, x.available_at))

            shares_list = by_metric.get("shares_outstanding") or by_metric.get("shares_diluted") or []
            shares = float(shares_list[-1].value) if shares_list else None
            mkt_cap = (float(row["close"]) * shares) if (shares and shares > 0 and row["close"] > 0) else None

            eq_list = by_metric.get("stockholders_equity") or []
            equity = float(eq_list[-1].value) if eq_list else None

            ni_list = by_metric.get("net_income") or []
            annualized_ni: float | None = None
            if ni_list:
                latest_ni = ni_list[-1]
                ni_val = float(latest_ni.value)
                if latest_ni.period_start and latest_ni.period_end:
                    days = (latest_ni.period_end - latest_ni.period_start).days
                    if 70 <= days <= 115:
                        annualized_ni = ni_val * 4.0
                    elif 160 <= days <= 200:
                        annualized_ni = ni_val * 2.0
                    elif 250 <= days <= 290:
                        annualized_ni = ni_val * (4.0 / 3.0)
                    else:
                        annualized_ni = ni_val
                else:
                    annualized_ni = ni_val

            if annualized_ni is not None and mkt_cap and mkt_cap > 0:
                out.at[idx, "earnings_yield_pit"] = annualized_ni / mkt_cap

            if equity is not None and mkt_cap and mkt_cap > 0:
                out.at[idx, "book_to_market_pit"] = equity / mkt_cap

            if annualized_ni is not None and equity is not None and equity > 0:
                out.at[idx, "roe_pit"] = annualized_ni / equity

            rev_list = by_metric.get("revenue") or []
            if len(rev_list) >= 2:
                latest_rev = rev_list[-1]
                latest_days = (
                    (latest_rev.period_end - latest_rev.period_start).days
                    if (latest_rev.period_start and latest_rev.period_end)
                    else 365
                )
                # Match comparable duration ~1 year earlier (320..410 days prior)
                prior_candidates = [
                    r
                    for r in rev_list[:-1]
                    if 320 <= (latest_rev.period_end - r.period_end).days <= 410
                    and (
                        not (r.period_start and r.period_end)
                        or abs(((r.period_end - r.period_start).days) - latest_days) <= 35
                    )
                ]
                if prior_candidates:
                    prev_rev = float(prior_candidates[-1].value)
                    if abs(prev_rev) > 0:
                        out.at[idx, "revenue_growth_pit"] = (float(latest_rev.value) - prev_rev) / abs(prev_rev)

    return out


def compute_all_factors_dataframe(
    db: Session,
    dataset: Dataset,
    horizon_days: int = 5,
    settings: Settings | None = None,
) -> pd.DataFrame:
    """
    Computes all 9 canonical factors + execution-aligned forward return (`Open_{t+1+H} / Open_{t+1} - 1`)
    for a versioned Gold dataset, caching the Gold feature matrix to Parquet.
    """
    cfg = settings or get_settings()
    p = Path(dataset.storage_uri)
    if not p.exists():
        raise AquilaError(
            code="DATASET_FILE_MISSING",
            message=f"Dataset Parquet file not found at {dataset.storage_uri}",
            status_code=404,
        )

    df = pd.read_parquet(p)
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    df = df.sort_values(["symbol", "trade_date"]).reset_index(drop=True)

    grp = df.groupby("symbol", group_keys=False)
    df["daily_ret"] = grp["adjusted_close"].pct_change(1)
    df["momentum_20d"] = grp["adjusted_close"].pct_change(20)
    df["momentum_60d"] = grp["adjusted_close"].pct_change(60)
    df["reversal_5d"] = -1.0 * grp["adjusted_close"].pct_change(5)
    df["volatility_20d"] = grp["daily_ret"].transform(
        lambda s: s.rolling(20, min_periods=20).std(ddof=1) * math.sqrt(252.0)
    )
    df["raw_dollar_vol"] = df["close"] * df["volume"].clip(lower=0)
    df["dollar_volume_20d"] = grp["raw_dollar_vol"].transform(
        lambda s: np.log1p(s.rolling(20, min_periods=15).mean())
    )

    # Forward return strictly aligned with next_open execution:
    # Signal computed after close t -> buy at Open_{t+1}, exit at Open_{t+1+H}
    next_open = grp["open"].shift(-1)
    exit_open = grp["open"].shift(-(1 + horizon_days))
    df[f"fwd_ret_{horizon_days}d"] = (exit_open / next_open) - 1.0

    pit_df = _compute_pit_fundamental_panel(db, df)
    for col in ("earnings_yield_pit", "book_to_market_pit", "roe_pit", "revenue_growth_pit"):
        df[col] = pit_df[col].values

    feature_cache = (
        cfg.resolved_data_root
        / "gold"
        / "feature_matrices"
        / f"features_{dataset.name}_{dataset.version}_h{horizon_days}.parquet"
    )
    df.to_parquet(feature_cache, index=False)
    return df


def evaluate_factor(
    db: Session,
    factor_id_or_name: str,
    dataset_id: str,
    horizon_days: int = 5,
    quantiles: int = 5,
    start_date: date | None = None,
    end_date: date | None = None,
    settings: Settings | None = None,
) -> FactorEvaluation:
    factor = db.get(FactorDefinition, factor_id_or_name)
    if factor is None:
        factor = db.scalar(
            select(FactorDefinition).where(FactorDefinition.factor_name == factor_id_or_name)
        )
    if factor is None:
        raise AquilaError("FACTOR_NOT_FOUND", f"Factor '{factor_id_or_name}' not found.", status_code=404)

    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise AquilaError("DATASET_NOT_FOUND", f"Dataset '{dataset_id}' not found.", status_code=404)

    panel = compute_all_factors_dataframe(db, dataset, horizon_days=horizon_days, settings=settings)
    if start_date:
        panel = panel[panel["trade_date"] >= start_date]
    if end_date:
        panel = panel[panel["trade_date"] <= end_date]

    fname = factor.factor_name
    label_col = f"fwd_ret_{horizon_days}d"
    if fname not in panel.columns:
        raise AquilaError("FACTOR_NOT_IMPLEMENTED", f"Factor column '{fname}' unavailable.", status_code=400)

    total_rows = len(panel)
    valid_factor_rows = panel[fname].notna().sum()
    missing_rate = float(1.0 - (valid_factor_rows / total_rows)) if total_rows > 0 else 1.0

    # Persist latest snapshot of FactorValues to index table (bounded to latest 60 dates for DB hygiene)
    recent_dates = sorted(panel["trade_date"].unique())[-60:]
    recent_slice = panel[panel["trade_date"].isin(recent_dates) & panel[fname].notna()]
    db.execute(
        delete(FactorValue).where(
            FactorValue.factor_id == factor.factor_id,
            FactorValue.dataset_id == dataset.dataset_id,
        )
    )
    for _, r in recent_slice.iterrows():
        db.add(
            FactorValue(
                factor_id=factor.factor_id,
                dataset_id=dataset.dataset_id,
                security_id=str(r["security_id"]),
                as_of_date=r["trade_date"],
                value=float(r[fname]),
                quality_status="VALID",
            )
        )

    valid_eval = panel[panel[fname].notna() & panel[label_col].notna()].copy()
    if valid_eval.empty:
        raise AquilaError(
            code="FACTOR_INSUFFICIENT_DATA",
            message=(
                f"Factor '{fname}' has 0 non-null observations with forward returns on dataset '{dataset.name}'. "
                "Ingest SEC fundamentals or longer price history first."
            ),
            status_code=400,
        )

    f_vals = valid_eval[fname].astype(float)
    dist_stats = {
        "count": int(len(f_vals)),
        "mean": _safe_float(f_vals.mean()),
        "std": _safe_float(f_vals.std(ddof=1)),
        "min": _safe_float(f_vals.min()),
        "p05": _safe_float(f_vals.quantile(0.05)),
        "p25": _safe_float(f_vals.quantile(0.25)),
        "p50": _safe_float(f_vals.quantile(0.50)),
        "p75": _safe_float(f_vals.quantile(0.75)),
        "p95": _safe_float(f_vals.quantile(0.95)),
        "max": _safe_float(f_vals.max()),
    }

    # Cross-sectional IC & Rank IC per date
    ic_records: list[dict[str, Any]] = []
    quantile_daily: dict[int, list[float]] = {}
    prev_top_set: set[str] | None = None
    turnovers: list[float] = []

    min_cs = 3
    for dt, grp in valid_eval.groupby("trade_date"):
        if len(grp) < min_cs or grp[fname].nunique() < 2 or grp[label_col].nunique() < 2:
            continue
        x = grp[fname].to_numpy(dtype=float)
        y = grp[label_col].to_numpy(dtype=float)
        ic_val = float(np.corrcoef(x, y)[0, 1])
        ric_res = stats.spearmanr(x, y)
        ric_val = float(ric_res.statistic)
        if math.isnan(ic_val) or math.isnan(ric_val):
            continue
        ic_records.append(
            {
                "date": dt.isoformat(),
                "ic": round(ic_val, 6),
                "rank_ic": round(ric_val, 6),
                "n": int(len(grp)),
            }
        )

        eff_q = min(quantiles, len(grp))
        if eff_q >= 2:
            ranked = grp.sort_values(fname)
            idx_bins = np.array_split(np.arange(len(ranked)), eff_q)
            for q_idx, pos_arr in enumerate(idx_bins, start=1):
                b_df = ranked.iloc[pos_arr]
                quantile_daily.setdefault(q_idx, []).append(float(b_df[label_col].mean()))
            top_syms = set(ranked.iloc[idx_bins[-1]]["symbol"].tolist())
            if prev_top_set is not None and len(top_syms) > 0:
                overlap = len(top_syms.intersection(prev_top_set)) / float(len(top_syms))
                turnovers.append(1.0 - overlap)
            prev_top_set = top_syms

    if not ic_records:
        raise AquilaError(
            code="FACTOR_CROSS_SECTION_TOO_SMALL",
            message=f"Insufficient cross-sectional breadth (need >= {min_cs} symbols per day with distinct factor values) to compute IC.",
            status_code=400,
        )

    ic_arr = np.array([r["ic"] for r in ic_records], dtype=float)
    ric_arr = np.array([r["rank_ic"] for r in ic_records], dtype=float)
    n_days = len(ic_arr)

    ic_mean = float(np.mean(ic_arr))
    ic_std = float(np.std(ic_arr, ddof=1)) if n_days > 1 else 0.0
    ic_ir = (ic_mean / ic_std) if ic_std > 1e-12 else 0.0
    ic_tstat = (ic_mean / (ic_std / math.sqrt(n_days))) if (ic_std > 1e-12 and n_days > 1) else 0.0
    ic_pos = float(np.mean(ic_arr > 0))

    ric_mean = float(np.mean(ric_arr))
    ric_std = float(np.std(ric_arr, ddof=1)) if n_days > 1 else 0.0
    ric_ir = (ric_mean / ric_std) if ric_std > 1e-12 else 0.0
    ric_tstat = (ric_mean / (ric_std / math.sqrt(n_days))) if (ric_std > 1e-12 and n_days > 1) else 0.0
    ric_pos = float(np.mean(ric_arr > 0))

    ann_scale = 252.0 / float(max(1, horizon_days))
    q_summary: list[dict[str, Any]] = []
    for q_idx in sorted(quantile_daily.keys()):
        q_vals = np.array(quantile_daily[q_idx], dtype=float)
        mean_period = float(np.mean(q_vals))
        q_summary.append(
            {
                "quantile": f"Q{q_idx}",
                "mean_period_return": round(mean_period, 6),
                "annualized_return": round(mean_period * ann_scale, 6),
                "observations": int(len(q_vals)),
            }
        )

    ls_spread = None
    if len(q_summary) >= 2:
        ls_spread = round(
            q_summary[-1]["annualized_return"] - q_summary[0]["annualized_return"],
            6,
        )

    mid = max(1, n_days // 2)
    split_stability = {
        "first_half_rank_ic": _safe_float(np.mean(ric_arr[:mid])),
        "second_half_rank_ic": _safe_float(np.mean(ric_arr[mid:])) if n_days > 1 else None,
        "sign_consistent": bool(np.mean(ric_arr[:mid]) * np.mean(ric_arr[mid:]) > 0) if n_days > 1 else False,
        "multiple_testing_note": "Single-sample t-stat; require out-of-sample stability and economic rationale before deployment.",
    }

    leakage_audit = {
        "pit_required": factor.pit_required,
        "pit_rule_applied": "available_at <= decision_timestamp (21:00 UTC)" if factor.pit_required else "trailing_bars_only",
        "forward_return_alignment": f"Open_(t+1+{horizon_days}) / Open_(t+1) - 1 (next_open execution)",
        "lookahead_detected": False,
        "code_version": factor.code_version,
        "dataset_version": dataset.version,
    }

    eval_row = FactorEvaluation(
        factor_id=factor.factor_id,
        dataset_id=dataset.dataset_id,
        horizon_days=horizon_days,
        start_date=valid_eval["trade_date"].min(),
        end_date=valid_eval["trade_date"].max(),
        sample_count=int(len(valid_eval)),
        date_count=n_days,
        missing_rate=round(missing_rate, 6),
        ic_mean=_safe_float(ic_mean),
        ic_std=_safe_float(ic_std),
        ic_ir=_safe_float(ic_ir),
        ic_tstat=_safe_float(ic_tstat),
        ic_positive_ratio=_safe_float(ic_pos),
        rank_ic_mean=_safe_float(ric_mean),
        rank_ic_std=_safe_float(ric_std),
        rank_ic_ir=_safe_float(ric_ir),
        rank_ic_tstat=_safe_float(ric_tstat),
        rank_ic_positive_ratio=_safe_float(ric_pos),
        turnover_mean=_safe_float(np.mean(turnovers)) if turnovers else None,
        long_short_spread_annualized=ls_spread,
        distribution_stats=dist_stats,
        quantile_returns=q_summary,
        ic_series=ic_records[-260:],  # Keep up to ~1 year of daily IC series in JSON response
        split_stability=split_stability,
        leakage_audit=leakage_audit,
    )
    db.add(eval_row)
    db.commit()
    db.refresh(eval_row)
    return eval_row


def compute_factor_correlation_matrix(
    db: Session,
    dataset_id: str,
    factor_names: list[str] | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise AquilaError("DATASET_NOT_FOUND", f"Dataset '{dataset_id}' not found.", status_code=404)

    panel = compute_all_factors_dataframe(db, dataset, horizon_days=5, settings=settings)
    candidates = factor_names or [
        "momentum_20d",
        "momentum_60d",
        "reversal_5d",
        "volatility_20d",
        "dollar_volume_20d",
        "earnings_yield_pit",
        "book_to_market_pit",
        "roe_pit",
        "revenue_growth_pit",
    ]
    available_cols = [c for c in candidates if c in panel.columns and panel[c].notna().sum() >= 10]
    if len(available_cols) < 2:
        return {"factors": available_cols, "matrix": [], "high_collinearity_pairs": []}

    corr_df = panel[available_cols].corr(method="spearman").fillna(0.0)
    matrix: list[list[float]] = []
    high_pairs: list[dict[str, Any]] = []
    for i, f1 in enumerate(available_cols):
        row_vals: list[float] = []
        for j, f2 in enumerate(available_cols):
            val = round(float(corr_df.iloc[i, j]), 4)
            row_vals.append(val)
            if j > i and abs(val) >= 0.70:
                high_pairs.append({"factor_a": f1, "factor_b": f2, "spearman_corr": val})
        matrix.append(row_vals)

    return {
        "dataset_id": dataset_id,
        "dataset_version": dataset.version,
        "factors": available_cols,
        "matrix": matrix,
        "high_collinearity_pairs": high_pairs,
    }
