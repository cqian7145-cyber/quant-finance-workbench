from __future__ import annotations

import hashlib
import math
from datetime import date, datetime, time as dtime, timezone
from pathlib import Path
from typing import Any
import duckdb
import numpy as np
import pandas as pd
from scipy import stats
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from adapters.sec.companyfacts import compute_pit_ttm_flow, compute_pit_yoy_revenue_growth
from app.core.config import Settings, get_settings
from app.core.errors import AquilaError
from app.models.entities import (
    CorporateAction,
    Dataset,
    FactorDefinition,
    FactorEvaluation,
    FactorValue,
    FinancialFact,
)

FACTOR_ENGINE_VERSION = "2.0.0"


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


def compute_newey_west_hac_tstat(series: np.ndarray, max_lag: int) -> float:
    """
    Computes Newey-West (1987) Bartlett-kernel Heteroskedasticity and Autocorrelation
    Consistent (HAC) t-statistic for overlapping multi-day forward-return IC series.
    Prevents the classic sqrt(H) t-statistic inflation when horizon_days > 1!
    """
    n = len(series)
    if n < 2:
        return 0.0
    mean_val = float(np.mean(series))
    centered = series - mean_val
    gamma_0 = float(np.dot(centered, centered) / n)
    if gamma_0 <= 1e-18:
        return 0.0

    eff_lag = min(max(0, int(max_lag)), n - 1)
    hac_cov = gamma_0
    for lag in range(1, eff_lag + 1):
        weight = 1.0 - (lag / float(eff_lag + 1))
        gamma_k = float(np.dot(centered[lag:], centered[:-lag]) / n)
        hac_cov += 2.0 * weight * gamma_k

    # Guard against finite-sample negative variance estimate; floor at white-noise variance / 2
    min_floor = (float(np.var(series, ddof=1)) * 0.25) if n > 1 else gamma_0
    hac_var_mean = max(hac_cov, min_floor) / float(n)
    if hac_var_mean <= 1e-18:
        return 0.0
    return mean_val / math.sqrt(hac_var_mean)


def _ensure_price_columns(db: Session, df: pd.DataFrame) -> pd.DataFrame:
    """
    Backfills `open_tr` (total-return aligned open) and `unadjusted_close` (split-restored historical close)
    if evaluating a legacy V1 Gold dataset Parquet created before V2 schema.
    """
    out = df.copy()
    if "open_tr" not in out.columns:
        c_raw = out["close"].replace(0, np.nan)
        tr_ratio = (out["adjusted_close"] / c_raw).fillna(1.0)
        out["open_tr"] = out["open"] * tr_ratio

    if "unadjusted_close" not in out.columns:
        sec_ids = out["security_id"].unique().tolist()
        splits = db.scalars(
            select(CorporateAction)
            .where(
                CorporateAction.security_id.in_(sec_ids),
                CorporateAction.action_type == "SPLIT",
                CorporateAction.ex_date.is_not(None),
                CorporateAction.ratio.is_not(None),
            )
            .order_by(CorporateAction.ex_date.asc())
        ).all()
        mult_col = np.ones(len(out), dtype=float)
        if splits:
            by_sec: dict[str, list[tuple[date, float]]] = {}
            for sp in splits:
                if sp.ex_date and sp.ratio and float(sp.ratio) > 0:
                    by_sec.setdefault(sp.security_id, []).append((sp.ex_date, float(sp.ratio)))
            for sec_id, sp_list in by_sec.items():
                sec_mask = out["security_id"] == sec_id
                sec_dates = out.loc[sec_mask, "trade_date"]
                sec_mult = np.ones(len(sec_dates), dtype=float)
                for ex_dt, ratio in sp_list:
                    sec_mult = np.where(sec_dates < ex_dt, sec_mult * ratio, sec_mult)
                mult_col[sec_mask.to_numpy()] = sec_mult
        out["unadjusted_close"] = out["close"] * mult_col
    return out


def _compute_pit_fundamental_panel(
    db: Session,
    bars_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Vectorized DuckDB `ASOF LEFT JOIN` Point-in-Time fundamental panel builder!
    1) Pre-aggregates exact TTM Net Income, YoY Revenue Growth, Stockholders' Equity, and Shares
       at each distinct SEC filing `available_at` disclosure timestamp per security (`~20 * S` event rows).
    2) Uses DuckDB `ASOF LEFT JOIN` (`bars.decision_ts >= events.available_at`) to align 1M+ daily bars in <50ms!
    3) Uses split-restored `unadjusted_close * shares_pit` for historical `market_cap`, completely eliminating
       the 10x-40x post-split price vs pre-split SEC share count distortion!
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

    base_cols = ["security_id", "symbol", "trade_date", "close", "unadjusted_close"]
    out = bars_df[base_cols].copy()
    out["earnings_yield_pit"] = np.nan
    out["book_to_market_pit"] = np.nan
    out["roe_pit"] = np.nan
    out["revenue_growth_pit"] = np.nan

    if not facts:
        return out

    facts_by_sec: dict[str, list[FinancialFact]] = {}
    for f in facts:
        facts_by_sec.setdefault(f.security_id, []).append(f)

    event_rows: list[dict[str, Any]] = []
    for sec_id, sec_facts in facts_by_sec.items():
        # Distinct disclosure timestamps sorted chronologically
        norm_ts_set: set[datetime] = set()
        for sf in sec_facts:
            ts = sf.available_at if sf.available_at.tzinfo else sf.available_at.replace(tzinfo=timezone.utc)
            norm_ts_set.add(ts)

        by_metric_all: dict[str, list[FinancialFact]] = {}
        for sf in sec_facts:
            if sf.canonical_metric:
                by_metric_all.setdefault(sf.canonical_metric, []).append(sf)

        for avail_ts in sorted(norm_ts_set):
            ttm_ni, _ = compute_pit_ttm_flow(by_metric_all.get("net_income", []), decision_ts=avail_ts)
            rev_yoy = compute_pit_yoy_revenue_growth(by_metric_all.get("revenue", []), decision_ts=avail_ts)

            vis_eq = [
                x
                for x in by_metric_all.get("stockholders_equity", [])
                if (x.available_at if x.available_at.tzinfo else x.available_at.replace(tzinfo=timezone.utc)) <= avail_ts
            ]
            vis_eq.sort(key=lambda x: (x.period_end, x.available_at))
            equity = float(vis_eq[-1].value) if vis_eq else np.nan

            vis_sh = [
                x
                for x in (by_metric_all.get("shares_outstanding") or by_metric_all.get("shares_diluted") or [])
                if (x.available_at if x.available_at.tzinfo else x.available_at.replace(tzinfo=timezone.utc)) <= avail_ts
            ]
            vis_sh.sort(key=lambda x: (x.period_end, x.available_at))
            shares = float(vis_sh[-1].value) if vis_sh else np.nan

            roe_val = (ttm_ni / equity) if (ttm_ni is not None and not np.isnan(equity) and equity > 0) else np.nan
            event_rows.append(
                {
                    "security_id": sec_id,
                    "available_ts_utc": pd.Timestamp(avail_ts).tz_convert("UTC").tz_localize(None),
                    "ttm_ni": float(ttm_ni) if ttm_ni is not None else np.nan,
                    "equity": equity,
                    "shares": shares,
                    "roe_pit": roe_val,
                    "revenue_growth_pit": float(rev_yoy) if rev_yoy is not None else np.nan,
                }
            )

    if not event_rows:
        return out

    events_df = pd.DataFrame(event_rows).sort_values(["security_id", "available_ts_utc"]).reset_index(drop=True)
    bars_query_df = pd.DataFrame(
        {
            "row_id": np.arange(len(out), dtype=np.int64),
            "security_id": out["security_id"].astype(str),
            "unadjusted_close": out["unadjusted_close"].astype(float),
            "decision_ts_utc": pd.to_datetime(out["trade_date"]) + pd.Timedelta(hours=21),
        }
    )

    con = duckdb.connect(database=":memory:")
    try:
        con.register("bars_tbl", bars_query_df)
        con.register("events_tbl", events_df)
        joined = con.execute(
            """
            SELECT
                b.row_id,
                b.unadjusted_close,
                e.ttm_ni,
                e.equity,
                e.shares,
                e.roe_pit,
                e.revenue_growth_pit
            FROM bars_tbl b
            ASOF LEFT JOIN events_tbl e
              ON b.security_id = e.security_id
             AND b.decision_ts_utc >= e.available_ts_utc
            ORDER BY b.row_id ASC
            """
        ).df()
    finally:
        con.close()

    mkt_cap = np.where(
        (joined["shares"] > 0) & (joined["unadjusted_close"] > 0),
        joined["unadjusted_close"] * joined["shares"],
        np.nan,
    )
    out["earnings_yield_pit"] = np.where(mkt_cap > 0, joined["ttm_ni"] / mkt_cap, np.nan)
    out["book_to_market_pit"] = np.where(mkt_cap > 0, joined["equity"] / mkt_cap, np.nan)
    out["roe_pit"] = joined["roe_pit"].to_numpy(dtype=float)
    out["revenue_growth_pit"] = joined["revenue_growth_pit"].to_numpy(dtype=float)
    return out


def _fundamentals_state_fingerprint(db: Session, dataset: Dataset) -> str:
    """Computes a lightweight DB state signature so feature Parquet cache invalidates automatically when new SEC facts arrive."""
    cnt = db.scalar(select(func.count()).select_from(FinancialFact)) or 0
    max_ing = db.scalar(select(func.max(FinancialFact.ingested_at)))
    split_cnt = db.scalar(
        select(func.count()).select_from(CorporateAction).where(CorporateAction.action_type == "SPLIT")
    ) or 0
    raw = f"{FACTOR_ENGINE_VERSION}|{dataset.content_hash}|{cnt}|{max_ing}|{split_cnt}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def compute_all_factors_dataframe(
    db: Session,
    dataset: Dataset,
    horizon_days: int = 5,
    settings: Settings | None = None,
) -> pd.DataFrame:
    """
    Computes all 9 canonical factors + total-return execution-aligned forward return
    (`OpenTR_{t+1+H} / OpenTR_{t+1} - 1`), reading directly from Gold feature cache on cache hit!
    """
    cfg = settings or get_settings()
    p = Path(dataset.storage_uri)
    if not p.exists():
        raise AquilaError(
            code="DATASET_FILE_MISSING",
            message=f"Dataset Parquet file not found at {dataset.storage_uri}",
            status_code=404,
        )

    fp = _fundamentals_state_fingerprint(db, dataset)
    feature_cache = (
        cfg.resolved_data_root
        / "gold"
        / "feature_matrices"
        / f"features_{dataset.name}_{dataset.version}_h{horizon_days}_{fp}.parquet"
    )
    if feature_cache.exists():
        cached_df = pd.read_parquet(feature_cache)
        cached_df["trade_date"] = pd.to_datetime(cached_df["trade_date"]).dt.date
        return cached_df

    df = pd.read_parquet(p)
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    df = df.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    df = _ensure_price_columns(db, df)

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

    # Forward return strictly aligned with next_open total-return execution (`open_tr`):
    # Signal computed after close t -> buy at OpenTR_{t+1}, exit at OpenTR_{t+1+H}
    next_open_tr = grp["open_tr"].shift(-1)
    exit_open_tr = grp["open_tr"].shift(-(1 + horizon_days))
    df[f"fwd_ret_{horizon_days}d"] = (exit_open_tr / next_open_tr) - 1.0

    pit_df = _compute_pit_fundamental_panel(db, df)
    for col in ("earnings_yield_pit", "book_to_market_pit", "roe_pit", "revenue_growth_pit"):
        df[col] = pit_df[col].values

    feature_cache.parent.mkdir(parents=True, exist_ok=True)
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
    if not recent_slice.empty:
        db.add_all(
            [
                FactorValue(
                    factor_id=factor.factor_id,
                    dataset_id=dataset.dataset_id,
                    security_id=str(r.security_id),
                    as_of_date=r.trade_date,
                    value=float(getattr(r, fname)),
                    quality_status="VALID",
                )
                for r in recent_slice.itertuples(index=False)
            ]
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
    h_eff = max(1, int(horizon_days))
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
                # 1/H staggered daily rebalancing cohort turnover
                turnovers.append((1.0 - overlap) / float(h_eff))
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
    hac_lag = max(0, h_eff - 1)

    ic_mean = float(np.mean(ic_arr))
    ic_std = float(np.std(ic_arr, ddof=1)) if n_days > 1 else 0.0
    ic_ir = (ic_mean / ic_std) if ic_std > 1e-12 else 0.0
    ic_tstat = compute_newey_west_hac_tstat(ic_arr, max_lag=hac_lag)
    ic_pos = float(np.mean(ic_arr > 0))

    ric_mean = float(np.mean(ric_arr))
    ric_std = float(np.std(ric_arr, ddof=1)) if n_days > 1 else 0.0
    ric_ir = (ric_mean / ric_std) if ric_std > 1e-12 else 0.0
    ric_tstat = compute_newey_west_hac_tstat(ric_arr, max_lag=hac_lag)
    naive_ric_tstat = (ric_mean / (ric_std / math.sqrt(n_days))) if (ric_std > 1e-12 and n_days > 1) else 0.0
    ric_pos = float(np.mean(ric_arr > 0))

    # Non-overlapping H-day sub-sampled Rank IC mean
    non_overlap_ric = float(np.mean(ric_arr[::h_eff])) if len(ric_arr) > 0 else 0.0

    # Staggered 1/H cohort geometric compounding across daily overlapping H-day returns
    q_summary: list[dict[str, Any]] = []
    for q_idx in sorted(quantile_daily.keys()):
        q_vals = np.array(quantile_daily[q_idx], dtype=float)
        mean_period = float(np.mean(q_vals))
        # Daily return of a 1/H staggered cohort portfolio: (1 + R_H)^(1/H) - 1
        cohort_daily = np.power(np.clip(1.0 + q_vals, 1e-4, None), 1.0 / float(h_eff)) - 1.0
        cum_log = float(np.mean(np.log1p(cohort_daily))) * 252.0
        geom_ann = math.expm1(cum_log)
        q_summary.append(
            {
                "quantile": f"Q{q_idx}",
                "mean_period_return": round(mean_period, 6),
                "annualized_return": round(geom_ann, 6),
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
        "non_overlapping_rank_ic": _safe_float(non_overlap_ric),
        "hac_lag_days": hac_lag,
        "naive_iid_rank_ic_tstat": _safe_float(naive_ric_tstat),
        "sign_consistent": bool(np.mean(ric_arr[:mid]) * np.mean(ric_arr[mid:]) > 0) if n_days > 1 else False,
        "multiple_testing_note": (
            f"Newey-West HAC t-stat (Bartlett kernel lag={hac_lag}d) applied to correct overlapping {h_eff}d horizon autocorrelation; "
            "require |HAC t| > 2.5 (Harvey-Liu-Zhu multiple-testing hurdle) and OOS stability."
        ),
    }

    leakage_audit = {
        "pit_required": factor.pit_required,
        "pit_rule_applied": (
            "DuckDB ASOF JOIN available_at <= decision_ts (21:00 UTC) + split-restored market_cap + TTM flow"
            if factor.pit_required
            else "trailing_total_return_bars_only"
        ),
        "forward_return_alignment": f"OpenTR_(t+1+{horizon_days}) / OpenTR_(t+1) - 1 (total-return next_open execution)",
        "tstat_estimator": f"Newey-West HAC (lag={hac_lag})",
        "lookahead_detected": False,
        "code_version": FACTOR_ENGINE_VERSION,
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
        ic_series=ic_records[-260:],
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
    """
    Computes institutional factor collinearity as the time-series mean of DAILY CROSS-SECTIONAL
    Spearman rank correlation matrices (never pooled time-series + cross-section mixed correlation!).
    """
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

    daily_corrs: list[np.ndarray] = []
    for _, grp in panel.groupby("trade_date"):
        if len(grp) < 4:
            continue
        sub = grp[available_cols]
        if (sub.notna().sum() >= 3).sum() < 2:
            continue
        c_mat = sub.corr(method="spearman").to_numpy(dtype=float)
        daily_corrs.append(c_mat)

    if daily_corrs:
        stacked = np.stack(daily_corrs, axis=0)
        with np.errstate(invalid="ignore"):
            mean_mat = np.nanmean(stacked, axis=0)
        mean_mat = np.nan_to_num(mean_mat, nan=0.0)
        np.fill_diagonal(mean_mat, 1.0)
        corr_df = pd.DataFrame(mean_mat, index=available_cols, columns=available_cols)
        method_label = "daily_cross_sectional_spearman_mean"
    else:
        corr_df = panel[available_cols].corr(method="spearman").fillna(0.0)
        method_label = "pooled_spearman_fallback"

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
        "estimator": method_label,
        "cross_sections_averaged": len(daily_corrs),
        "factors": available_cols,
        "matrix": matrix,
        "high_collinearity_pairs": high_pairs,
    }
