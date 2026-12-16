from __future__ import annotations

import hashlib
import math
import pickle
import subprocess
from datetime import date
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings, WORKSPACE_ROOT
from app.core.errors import AquilaError
from app.models.entities import Dataset, Experiment
from app.services.factor_engine import compute_all_factors_dataframe
from workers.qlib.runner import run_qlib_lightgbm_subprocess


SUPPORTED_MODELS = {"baseline_equal", "linear", "ridge", "lightgbm"}


def _current_git_commit() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=str(WORKSPACE_ROOT),
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except Exception:
        pass
    return "uncommitted-working-tree"


def apply_purged_embargo_split(
    panel: pd.DataFrame,
    train_start: date,
    train_end: date,
    valid_start: date,
    valid_end: date,
    test_start: date,
    test_end: date,
    horizon_days: int,
    purge_days: int = 5,
    embargo_days: int = 2,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """
    Enforces strict chronological time-series split with Purged & Embargoed boundaries
    so forward-return labels of horizon H never leak across Train -> Valid or Valid -> Test!
    """
    if not (train_start <= train_end < valid_start <= valid_end < test_start <= test_end):
        raise AquilaError(
            code="CHRONOLOGICAL_SPLIT_VIOLATION",
            message=(
                "Time splits must satisfy: train_start <= train_end < valid_start <= valid_end < test_start <= test_end. "
                "Random shuffling or overlapping windows are prohibited."
            ),
            status_code=400,
        )

    effective_purge = max(int(purge_days), int(horizon_days))
    effective_embargo = max(0, int(embargo_days))

    unique_dates = sorted(panel["trade_date"].unique().tolist())
    date_to_idx = {d: idx for idx, d in enumerate(unique_dates)}

    def _first_idx_ge(target: date) -> int:
        for d in unique_dates:
            if d >= target:
                return date_to_idx[d]
        return len(unique_dates)

    valid_first_idx = _first_idx_ge(valid_start)
    test_first_idx = _first_idx_ge(test_start)

    # Purge training rows whose forward label window (t+1 .. t+1+H) reaches into valid_start
    max_allowed_train_idx = valid_first_idx - effective_purge - 1
    # Purge validation rows whose forward label window reaches into test_start, plus embargo at start
    min_allowed_valid_idx = valid_first_idx + effective_embargo
    max_allowed_valid_idx = test_first_idx - effective_purge - 1
    min_allowed_test_idx = test_first_idx + effective_embargo

    panel_idx = panel["trade_date"].map(date_to_idx)

    raw_train = panel[(panel["trade_date"] >= train_start) & (panel["trade_date"] <= train_end)]
    train_df = panel[
        (panel["trade_date"] >= train_start)
        & (panel["trade_date"] <= train_end)
        & (panel_idx <= max_allowed_train_idx)
    ].copy()

    raw_valid = panel[(panel["trade_date"] >= valid_start) & (panel["trade_date"] <= valid_end)]
    valid_df = panel[
        (panel["trade_date"] >= valid_start)
        & (panel["trade_date"] <= valid_end)
        & (panel_idx >= min_allowed_valid_idx)
        & (panel_idx <= max_allowed_valid_idx)
    ].copy()

    raw_test = panel[(panel["trade_date"] >= test_start) & (panel["trade_date"] <= test_end)]
    test_df = panel[
        (panel["trade_date"] >= test_start)
        & (panel["trade_date"] <= test_end)
        & (panel_idx >= min_allowed_test_idx)
    ].copy()

    audit = {
        "effective_purge_trading_days": effective_purge,
        "effective_embargo_trading_days": effective_embargo,
        "purged_train_rows": int(len(raw_train) - len(train_df)),
        "purged_or_embargoed_valid_rows": int(len(raw_valid) - len(valid_df)),
        "embargoed_test_rows": int(len(raw_test) - len(test_df)),
        "leakage_free": True,
    }
    return train_df, valid_df, test_df, audit


def _evaluate_predictions(df_split: pd.DataFrame, label_col: str) -> dict[str, Any]:
    ics: list[float] = []
    rics: list[float] = []
    for _, grp in df_split.groupby("trade_date"):
        if len(grp) < 3 or grp["prediction"].nunique() < 2 or grp[label_col].nunique() < 2:
            continue
        p = grp["prediction"].to_numpy(dtype=float)
        y = grp[label_col].to_numpy(dtype=float)
        ic = float(np.corrcoef(p, y)[0, 1])
        ric = float(np.corrcoef(pd.Series(p).rank(), pd.Series(y).rank())[0, 1])
        if not math.isnan(ic):
            ics.append(ic)
        if not math.isnan(ric):
            rics.append(ric)
    err = df_split["prediction"].to_numpy(dtype=float) - df_split[label_col].to_numpy(dtype=float)
    rmse = float(np.sqrt(np.mean(err**2))) if len(err) else 0.0
    hit_rate = float(np.mean(np.sign(df_split["prediction"]) == np.sign(df_split[label_col]))) if len(err) else 0.0
    return {
        "rows": int(len(df_split)),
        "days": len(ics),
        "rmse": round(rmse, 6),
        "ic_mean": round(float(np.mean(ics)), 6) if ics else 0.0,
        "rank_ic_mean": round(float(np.mean(rics)), 6) if rics else 0.0,
        "directional_hit_rate": round(hit_rate, 6),
    }


def run_model_experiment(
    db: Session,
    dataset_id: str,
    name: str,
    model_type: str,
    features: list[str],
    train_start: date,
    train_end: date,
    valid_start: date,
    valid_end: date,
    test_start: date,
    test_end: date,
    horizon_days: int = 5,
    purge_days: int = 5,
    embargo_days: int = 2,
    parameters: dict[str, Any] | None = None,
    engine: str = "auto",
    random_seed: int = 42,
    settings: Settings | None = None,
) -> Experiment:
    cfg = settings or get_settings()
    mtype = model_type.strip().lower()
    if mtype not in SUPPORTED_MODELS:
        raise AquilaError(
            code="UNSUPPORTED_MODEL_TYPE",
            message=f"Model '{model_type}' is not supported in V1. Allowed: {sorted(SUPPORTED_MODELS)}.",
            status_code=400,
        )

    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise AquilaError("DATASET_NOT_FOUND", f"Dataset '{dataset_id}' not found.", status_code=404)

    qlib_exe_exists = Path(cfg.qlib_python_exe).exists()
    resolved_engine = (
        "qlib"
        if (engine == "qlib" or (engine == "auto" and mtype == "lightgbm" and qlib_exe_exists))
        else "aquila-ml"
    )

    label_col = f"fwd_ret_{horizon_days}d"
    env_hash = hashlib.sha256(f"{resolved_engine}|{mtype}|{cfg.qlib_python_exe}".encode("utf-8")).hexdigest()[:16]

    exp = Experiment(
        dataset_id=dataset.dataset_id,
        name=name,
        engine=resolved_engine,
        model_type=mtype,
        parameters=parameters or {},
        features=features,
        label_spec={"horizon_days": horizon_days, "target": f"Open_(t+1+{horizon_days})/Open_(t+1) - 1"},
        train_start=train_start,
        train_end=train_end,
        valid_start=valid_start,
        valid_end=valid_end,
        test_start=test_start,
        test_end=test_end,
        purge_days=max(purge_days, horizon_days),
        embargo_days=embargo_days,
        random_seed=random_seed,
        code_commit=_current_git_commit(),
        environment_lock_hash=env_hash,
        status="RUNNING",
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)

    try:
        panel = compute_all_factors_dataframe(db, dataset, horizon_days=horizon_days, settings=cfg)
        missing_feats = [f for f in features if f not in panel.columns]
        if missing_feats:
            raise AquilaError("UNKNOWN_FEATURES", f"Unknown feature columns: {missing_feats}", status_code=400)

        labeled = panel[panel[label_col].notna()].copy()
        # Require at least 1 non-null requested feature per row
        labeled = labeled[labeled[features].notna().any(axis=1)].copy()

        train_df, valid_df, test_df, split_audit = apply_purged_embargo_split(
            labeled,
            train_start=train_start,
            train_end=train_end,
            valid_start=valid_start,
            valid_end=valid_end,
            test_start=test_start,
            test_end=test_end,
            horizon_days=horizon_days,
            purge_days=purge_days,
            embargo_days=embargo_days,
        )
        if len(train_df) < 20 or len(valid_df) < 5 or len(test_df) < 5:
            raise AquilaError(
                code="INSUFFICIENT_SPLIT_SAMPLES",
                message=(
                    f"Insufficient samples after Purge/Embargo isolation "
                    f"(train={len(train_df)}, valid={len(valid_df)}, test={len(test_df)}). "
                    "Widen date intervals or ingest earlier historical bars."
                ),
                status_code=400,
            )

        pred_path = cfg.resolved_data_root / "artifacts" / "predictions" / f"exp_{exp.experiment_id}.parquet"
        model_path = cfg.resolved_data_root / "artifacts" / "models" / f"exp_{exp.experiment_id}.pkl"

        if resolved_engine == "qlib" and mtype == "lightgbm":
            qlib_res = run_qlib_lightgbm_subprocess(
                qlib_python_exe=cfg.qlib_python_exe,
                train_df=train_df,
                valid_df=valid_df,
                test_df=test_df,
                features=features,
                label_col=label_col,
                parameters=parameters or {},
                random_seed=random_seed,
                predictions_out=pred_path,
                model_out=model_path,
            )
            exp.metrics = {
                "train": qlib_res["train"],
                "valid": qlib_res["valid"],
                "test": qlib_res["test"],
                "split_audit": split_audit,
                "worker_runtime": {
                    "qlib_version": qlib_res["qlib_version"],
                    "lightgbm_version": qlib_res["lightgbm_version"],
                },
            }
            exp.feature_importance = qlib_res["feature_importance"]
            exp.predictions_uri = qlib_res["predictions_uri"]
            exp.artifact_uri = qlib_res["artifact_uri"]
        else:
            # Fit preprocessing strictly on TRAIN split only!
            if mtype == "baseline_equal":
                imputer = SimpleImputer(strategy="median")
                scaler = StandardScaler()
                x_tr = scaler.fit_transform(imputer.fit_transform(train_df[features]))
                x_va = scaler.transform(imputer.transform(valid_df[features]))
                x_te = scaler.transform(imputer.transform(test_df[features]))
                train_df["prediction"] = np.mean(x_tr, axis=1)
                valid_df["prediction"] = np.mean(x_va, axis=1)
                test_df["prediction"] = np.mean(x_te, axis=1)
                feat_imp = [
                    {"feature": f, "importance": round(1.0 / len(features), 6)} for f in features
                ]
                fitted_obj: Any = {"imputer": imputer, "scaler": scaler, "weights": "equal_zscore"}
            else:
                if mtype == "linear":
                    reg: Any = LinearRegression()
                elif mtype == "ridge":
                    alpha = float((parameters or {}).get("alpha", 10.0))
                    reg = Ridge(alpha=alpha, random_state=random_seed)
                else:
                    # Fallback gradient boosted trees if Qlib Conda env absent on another machine
                    reg = HistGradientBoostingRegressor(
                        max_iter=int((parameters or {}).get("n_estimators", 120)),
                        learning_rate=float((parameters or {}).get("learning_rate", 0.05)),
                        max_depth=int((parameters or {}).get("max_depth", 4)),
                        random_state=random_seed,
                    )

                pipe = Pipeline(
                    [
                        ("imputer", SimpleImputer(strategy="median")),
                        ("scaler", StandardScaler()),
                        ("regressor", reg),
                    ]
                )
                pipe.fit(train_df[features], train_df[label_col].to_numpy(dtype=float))
                train_df["prediction"] = pipe.predict(train_df[features])
                valid_df["prediction"] = pipe.predict(valid_df[features])
                test_df["prediction"] = pipe.predict(test_df[features])
                fitted_obj = pipe

                if hasattr(reg, "coef_"):
                    coefs = np.abs(np.asarray(reg.coef_, dtype=float))
                    denom = float(np.sum(coefs)) or 1.0
                    feat_imp = [
                        {"feature": f, "importance": round(float(c) / denom, 6), "raw_coef": round(float(rc), 6)}
                        for f, c, rc in sorted(
                            zip(features, coefs, reg.coef_), key=lambda x: x[1], reverse=True
                        )
                    ]
                else:
                    feat_imp = [{"feature": f, "importance": round(1.0 / len(features), 6)} for f in features]

            train_df["split"] = "train"
            valid_df["split"] = "valid"
            test_df["split"] = "test"
            pred_out = pd.concat(
                [
                    train_df[["security_id", "symbol", "trade_date", "split", label_col, "prediction"]],
                    valid_df[["security_id", "symbol", "trade_date", "split", label_col, "prediction"]],
                    test_df[["security_id", "symbol", "trade_date", "split", label_col, "prediction"]],
                ],
                ignore_index=True,
            ).rename(columns={label_col: "label"})
            pred_out.to_parquet(pred_path, index=False)
            with model_path.open("wb") as f:
                pickle.dump(fitted_obj, f)

            exp.metrics = {
                "train": _evaluate_predictions(train_df, label_col),
                "valid": _evaluate_predictions(valid_df, label_col),
                "test": _evaluate_predictions(test_df, label_col),
                "split_audit": split_audit,
            }
            exp.feature_importance = feat_imp
            exp.predictions_uri = str(pred_path)
            exp.artifact_uri = str(model_path)

        exp.status = "SUCCEEDED"
        db.commit()
        db.refresh(exp)
        return exp
    except Exception as exc:
        # Preserve failed experiment record and full diagnostics (product principle #7: failure is an asset)
        exp.status = "FAILED"
        exp.error_log = str(exc)
        db.commit()
        raise
