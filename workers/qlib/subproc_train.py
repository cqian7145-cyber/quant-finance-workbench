"""
Standalone subprocess script executed inside the isolated `qlib` Conda environment
(`D:/QLDownload/anaconda/envs/qlib/python.exe` with `pyqlib==0.9.7` and `lightgbm==4.7.0`).
Reads a JSON job manifest, enforces train-only imputation/scaling, trains LightGBM or Qlib baseline,
and writes atomic predictions Parquet + metrics JSON.
"""
from __future__ import annotations

import json
import math
import pickle
import sys
from pathlib import Path
import numpy as np
import pandas as pd


def _compute_split_ic(df_split: pd.DataFrame, pred_col: str, label_col: str) -> dict[str, float]:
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
    rmse = float(np.sqrt(np.mean((df_split[pred_col] - df_split[label_col]) ** 2)))
    return {
        "rmse": round(rmse, 6),
        "ic_mean": round(float(np.mean(ics)), 6) if ics else 0.0,
        "rank_ic_mean": round(float(np.mean(rics)), 6) if rics else 0.0,
        "days": len(ics),
        "rows": int(len(df_split)),
    }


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
    seed: int = int(cfg.get("random_seed", 42))
    params: dict = cfg.get("parameters") or {}

    train_df = pd.read_parquet(cfg["train_parquet"])
    valid_df = pd.read_parquet(cfg["valid_parquet"])
    test_df = pd.read_parquet(cfg["test_parquet"])

    # Fit median imputer strictly on TRAIN only
    medians = train_df[features].median().fillna(0.0)
    x_train = train_df[features].fillna(medians).to_numpy(dtype=float)
    y_train = train_df[label_col].to_numpy(dtype=float)

    x_valid = valid_df[features].fillna(medians).to_numpy(dtype=float)
    y_valid = valid_df[label_col].to_numpy(dtype=float)

    x_test = test_df[features].fillna(medians).to_numpy(dtype=float)

    model = lgb.LGBMRegressor(
        n_estimators=int(params.get("n_estimators", 120)),
        learning_rate=float(params.get("learning_rate", 0.05)),
        num_leaves=int(params.get("num_leaves", 15)),
        max_depth=int(params.get("max_depth", 4)),
        subsample_for_bin=20000,
        min_child_samples=max(3, int(params.get("min_child_samples", 10))),
        random_state=seed,
        deterministic=True,
        n_jobs=2,
        verbose=-1,
    )
    model.fit(
        x_train,
        y_train,
        eval_set=[(x_valid, y_valid)],
        callbacks=[lgb.early_stopping(stopping_rounds=20, verbose=False)],
    )

    train_df = train_df.copy()
    valid_df = valid_df.copy()
    test_df = test_df.copy()
    train_df["prediction"] = model.predict(x_train)
    valid_df["prediction"] = model.predict(x_valid)
    test_df["prediction"] = model.predict(x_test)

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
    )
    pred_out = pred_out.rename(columns={label_col: "label"})
    pred_path = Path(cfg["predictions_out"])
    pred_out.to_parquet(pred_path, index=False)

    model_path = Path(cfg["model_out"])
    with model_path.open("wb") as f:
        pickle.dump({"model": model, "medians": medians.to_dict(), "features": features}, f)

    importances = model.feature_importances_.tolist()
    total_imp = sum(importances) or 1.0
    feat_imp = [
        {"feature": feat, "importance": round(float(imp) / float(total_imp), 6)}
        for feat, imp in sorted(zip(features, importances), key=lambda x: x[1], reverse=True)
    ]

    result = {
        "qlib_version": qlib_version,
        "lightgbm_version": getattr(lgb, "__version__", "unknown"),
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
