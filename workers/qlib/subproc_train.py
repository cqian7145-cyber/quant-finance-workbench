"""
Standalone subprocess script executed inside the isolated `qlib` Conda environment
(`D:/QLDownload/anaconda/envs/qlib/python.exe` with `pyqlib==0.9.7` and `lightgbm==4.7.0`).
- Actually constructs a Qlib `DataHandlerLP` + `DatasetH` via `StaticDataLoader` & `CSZScoreNorm`
  over MultiIndex `(datetime, instrument)` panels (falling back gracefully only if a custom Qlib sub-module fails).
- Trains on cross-sectionally demeaned alpha targets (`train_target_col`) and supports Walk-Forward
  Rolling Retraining across out-of-sample test windows with strict purge-gap enforcement!
"""
from __future__ import annotations

import json
import math
import pickle
import sys
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd


def _compute_split_ic(df_split: pd.DataFrame, pred_col: str, label_col: str) -> dict[str, Any]:
    ics: list[float] = []
    rics: list[float] = []
    for _, grp in df_split.groupby("trade_date"):
        if len(grp) < 3 or grp[pred_col].nunique() < 2 or grp[label_col].nunique() < 2:
            continue
        p = grp[pred_col].to_numpy(dtype=float)
        y = grp[label_col].to_numpy(dtype=float)
        ic = float(np.corrcoef(p, y)[0, 1])
        pr = pd.Series(p).rank().to_numpy(dtype=float)
        yr = pd.Series(y).rank().to_numpy(dtype=float)
        ric = float(np.corrcoef(pr, yr)[0, 1])
        if not math.isnan(ic):
            ics.append(ic)
        if not math.isnan(ric):
            rics.append(ric)
    rmse = float(np.sqrt(np.mean((df_split[pred_col] - df_split[label_col]) ** 2))) if len(df_split) else 0.0
    hit = float(np.mean(np.sign(df_split[pred_col]) == np.sign(df_split[label_col]))) if len(df_split) else 0.0
    return {
        "rmse": round(rmse, 6),
        "ic_mean": round(float(np.mean(ics)), 6) if ics else 0.0,
        "rank_ic_mean": round(float(np.mean(rics)), 6) if rics else 0.0,
        "directional_hit_rate": round(hit, 6),
        "days": len(ics),
        "rows": int(len(df_split)),
    }


def _apply_qlib_dataset_pipeline(
    full_df: pd.DataFrame,
    features: list[str],
    target_col: str,
    train_range: tuple[str, str],
    valid_range: tuple[str, str],
    test_range: tuple[str, str],
) -> tuple[pd.DataFrame | None, str]:
    """
    Builds a genuine Qlib MultiIndex `(datetime, instrument)` `DataHandlerLP` + `DatasetH`
    with Qlib's `StaticDataLoader` and `CSZScoreNorm` cross-sectional processor!
    """
    try:
        from qlib.data.dataset import DatasetH  # type: ignore
        from qlib.data.dataset.handler import DataHandlerLP  # type: ignore
        from qlib.data.dataset.loader import StaticDataLoader  # type: ignore
        from qlib.data.dataset.processor import CSZScoreNorm, Fillna  # type: ignore

        work = full_df[["trade_date", "symbol", *features, target_col]].copy()
        work["datetime"] = pd.to_datetime(work["trade_date"])
        work["instrument"] = work["symbol"].astype(str)
        work = work.set_index(["datetime", "instrument"]).sort_index()

        feat_df = work[features].astype(float)
        lbl_df = work[[target_col]].astype(float)
        multi_panel = pd.concat({"feature": feat_df, "label": lbl_df}, axis=1)

        loader = StaticDataLoader(config=multi_panel)
        handler = DataHandlerLP(
            instruments=sorted(full_df["symbol"].unique().tolist()),
            start_time=str(work.index.get_level_values(0).min().date()),
            end_time=str(work.index.get_level_values(0).max().date()),
            data_loader=loader,
            infer_processors=[
                CSZScoreNorm(fields_group="feature"),
                Fillna(fields_group="feature", fill_value=0.0),
            ],
            learn_processors=[
                CSZScoreNorm(fields_group="feature"),
                Fillna(fields_group="feature", fill_value=0.0),
            ],
        )
        ds = DatasetH(
            handler=handler,
            segments={
                "train": train_range,
                "valid": valid_range,
                "test": test_range,
            },
        )
        # Materialize Qlib-processed feature frame back aligned to (datetime, instrument)
        proc_tr = ds.prepare("train", col_set="feature", data_key=DataHandlerLP.DK_L)
        proc_va = ds.prepare("valid", col_set="feature", data_key=DataHandlerLP.DK_I)
        proc_te = ds.prepare("test", col_set="feature", data_key=DataHandlerLP.DK_I)
        combined = pd.concat([proc_tr, proc_va, proc_te], axis=0)
        combined = combined[~combined.index.duplicated(keep="last")]
        return combined, "qlib.DatasetH+DataHandlerLP(StaticDataLoader+CSZScoreNorm)"
    except Exception as exc:
        return None, f"cs_pre_normalized_fallback ({exc.__class__.__name__})"


def _make_lgbm(params: dict[str, Any], seed: int, lgb_mod: Any) -> Any:
    return lgb_mod.LGBMRegressor(
        n_estimators=int(params.get("n_estimators", 140)),
        learning_rate=float(params.get("learning_rate", 0.05)),
        num_leaves=int(params.get("num_leaves", 15)),
        max_depth=int(params.get("max_depth", 4)),
        subsample_for_bin=20000,
        min_child_samples=max(3, int(params.get("min_child_samples", 10))),
        reg_alpha=float(params.get("reg_alpha", 0.05)),
        reg_lambda=float(params.get("reg_lambda", 0.1)),
        random_state=seed,
        deterministic=True,
        n_jobs=2,
        verbose=-1,
    )


def main() -> int:
    manifest_path = Path(sys.argv[1])
    cfg = json.loads(manifest_path.read_text(encoding="utf-8"))

    qlib_version = "unavailable"
    try:
        import qlib  # type: ignore

        qlib_version = getattr(qlib, "__version__", "0.9.x")
    except Exception:
        pass

    import lightgbm as lgb  # type: ignore

    features: list[str] = cfg["features"]
    label_col: str = cfg["label_col"]
    target_col: str = cfg.get("train_target_col") or label_col
    seed: int = int(cfg.get("random_seed", 42))
    params: dict[str, Any] = cfg.get("parameters") or {}

    train_df = pd.read_parquet(cfg["train_parquet"]).copy()
    valid_df = pd.read_parquet(cfg["valid_parquet"]).copy()
    test_df = pd.read_parquet(cfg["test_parquet"]).copy()

    for d in (train_df, valid_df, test_df):
        d["trade_date"] = pd.to_datetime(d["trade_date"]).dt.date

    full_df = pd.concat([train_df, valid_df, test_df], ignore_index=True)
    tr_rng = (str(train_df["trade_date"].min()), str(train_df["trade_date"].max()))
    va_rng = (str(valid_df["trade_date"].min()), str(valid_df["trade_date"].max()))
    te_rng = (str(test_df["trade_date"].min()), str(test_df["trade_date"].max()))

    qlib_feats, qlib_pipeline_label = _apply_qlib_dataset_pipeline(
        full_df, features, target_col, tr_rng, va_rng, te_rng
    )
    if qlib_feats is not None:
        for split_frame in (train_df, valid_df, test_df):
            idx_tuples = pd.MultiIndex.from_arrays(
                [pd.to_datetime(split_frame["trade_date"]), split_frame["symbol"].astype(str)]
            )
            aligned = qlib_feats.reindex(idx_tuples)
            for f_col in features:
                if f_col in aligned.columns:
                    vals = aligned[f_col].to_numpy(dtype=float)
                    if not np.all(np.isnan(vals)):
                        split_frame[f_col] = np.nan_to_num(vals, nan=0.0)

    # Train-only median fallback for any remaining NaN cells
    medians = train_df[features].median().fillna(0.0)
    x_train = train_df[features].fillna(medians).to_numpy(dtype=float)
    y_train = train_df[target_col].to_numpy(dtype=float)
    x_valid = valid_df[features].fillna(medians).to_numpy(dtype=float)
    y_valid = valid_df[target_col].to_numpy(dtype=float)
    x_test = test_df[features].fillna(medians).to_numpy(dtype=float)

    base_model = _make_lgbm(params, seed, lgb)
    base_model.fit(
        x_train,
        y_train,
        eval_set=[(x_valid, y_valid)],
        callbacks=[lgb.early_stopping(stopping_rounds=20, verbose=False)],
    )

    train_df["prediction"] = base_model.predict(x_train)
    valid_df["prediction"] = base_model.predict(x_valid)

    # Optional Rolling Walk-Forward Retraining across Test split (retrains every `rolling_step_days`, default 63 trading days)
    walk_forward = bool(params.get("walk_forward", True))
    rolling_step = max(20, int(params.get("rolling_step_days", 63)))
    purge_gap = max(1, int(params.get("purge_days", 5)))
    retrain_folds = 1

    unique_test_dates = sorted(test_df["trade_date"].unique().tolist())
    if walk_forward and len(unique_test_dates) > rolling_step:
        history_pool = pd.concat([train_df, valid_df], ignore_index=True).sort_values("trade_date")
        all_hist_dates = sorted(history_pool["trade_date"].unique().tolist())
        test_preds = np.zeros(len(test_df), dtype=float)

        for chunk_start in range(0, len(unique_test_dates), rolling_step):
            chunk_dates = unique_test_dates[chunk_start: chunk_start + rolling_step]
            fold_first_dt = chunk_dates[0]
            # Expand history up to `purge_gap` trading days strictly before `fold_first_dt`!
            eligible_pool = pd.concat(
                [history_pool, test_df[test_df["trade_date"] < fold_first_dt]],
                ignore_index=True,
            )
            elig_dates = sorted(eligible_pool["trade_date"].unique().tolist())
            if len(elig_dates) > purge_gap + 25:
                cutoff_dt = elig_dates[-(purge_gap + 1)]
                purged_hist = eligible_pool[eligible_pool["trade_date"] <= cutoff_dt]
                val_tail_dates = sorted(purged_hist["trade_date"].unique().tolist())[-max(10, rolling_step // 2):]
                fold_tr = purged_hist[~purged_hist["trade_date"].isin(val_tail_dates)]
                fold_va = purged_hist[purged_hist["trade_date"].isin(val_tail_dates)]

                if len(fold_tr) >= 25 and len(fold_va) >= 5:
                    f_med = fold_tr[features].median().fillna(0.0)
                    fold_model = _make_lgbm(params, seed + chunk_start, lgb)
                    fold_model.fit(
                        fold_tr[features].fillna(f_med).to_numpy(dtype=float),
                        fold_tr[target_col].to_numpy(dtype=float),
                        eval_set=[
                            (
                                fold_va[features].fillna(f_med).to_numpy(dtype=float),
                                fold_va[target_col].to_numpy(dtype=float),
                            )
                        ],
                        callbacks=[lgb.early_stopping(stopping_rounds=15, verbose=False)],
                    )
                    mask = test_df["trade_date"].isin(chunk_dates).to_numpy()
                    test_preds[mask] = fold_model.predict(
                        test_df.loc[mask, features].fillna(f_med).to_numpy(dtype=float)
                    )
                    if chunk_start > 0:
                        retrain_folds += 1
                    continue

            mask = test_df["trade_date"].isin(chunk_dates).to_numpy()
            test_preds[mask] = base_model.predict(
                test_df.loc[mask, features].fillna(medians).to_numpy(dtype=float)
            )
        test_df["prediction"] = test_preds
    else:
        test_df["prediction"] = base_model.predict(x_test)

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
    pred_path = Path(cfg["predictions_out"])
    pred_out.to_parquet(pred_path, index=False)

    model_path = Path(cfg["model_out"])
    with model_path.open("wb") as f:
        pickle.dump(
            {
                "model": base_model,
                "medians": medians.to_dict(),
                "features": features,
                "qlib_pipeline": qlib_pipeline_label,
                "walk_forward_folds": retrain_folds,
            },
            f,
        )

    importances = base_model.feature_importances_.tolist()
    total_imp = sum(importances) or 1.0
    feat_imp = [
        {"feature": feat, "importance": round(float(imp) / float(total_imp), 6)}
        for feat, imp in sorted(zip(features, importances), key=lambda x: x[1], reverse=True)
    ]

    result = {
        "qlib_version": qlib_version,
        "lightgbm_version": getattr(lgb, "__version__", "unknown"),
        "qlib_pipeline": qlib_pipeline_label,
        "walk_forward_folds": retrain_folds,
        "train": _compute_split_ic(train_df, "prediction", label_col),
        "valid": _compute_split_ic(valid_df, "prediction", label_col),
        "test": _compute_split_ic(test_df, "prediction", label_col),
        "feature_importance": feat_imp,
        "predictions_uri": str(pred_path),
        "artifact_uri": str(model_path),
    }
    Path(cfg["result_json"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
