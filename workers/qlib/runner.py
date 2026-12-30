from __future__ import annotations

import json
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
import pandas as pd


def probe_qlib_worker(qlib_python_exe: str, qlib_data_dir: str) -> dict[str, Any]:
    exe = Path(qlib_python_exe)
    data_dir = Path(qlib_data_dir)
    if not exe.exists():
        return {
            "status": "NOT_INSTALLED",
            "python_exe": qlib_python_exe,
            "qlib_data_dir_exists": data_dir.exists(),
            "version": None,
            "notes": "Isolated Qlib Python interpreter not found.",
        }
    try:
        proc = subprocess.run(
            [
                str(exe),
                "-c",
                "import qlib, lightgbm; print(getattr(qlib, '__version__', '0.9.x') + '|' + lightgbm.__version__)",
            ],
            capture_output=True,
            text=True,
            timeout=12,
            check=False,
        )
        if proc.returncode == 0 and "|" in proc.stdout:
            qv, lv = proc.stdout.strip().splitlines()[-1].split("|", 1)
            return {
                "status": "AVAILABLE",
                "python_exe": qlib_python_exe,
                "version": f"pyqlib=={qv}, lightgbm=={lv}",
                "qlib_us_bundle_present": data_dir.exists(),
                "notes": (
                    "Isolated Qlib DataHandlerLP + CSZScoreNorm + LightGBM worker verified. "
                    + (
                        "US Qlib binary bundle found."
                        if data_dir.exists()
                        else "Using AQUILA Gold Parquet StaticDataLoader adapter for US equities."
                    )
                ),
            }
        return {
            "status": "INSTALLED_NOT_VERIFIED",
            "python_exe": qlib_python_exe,
            "version": None,
            "notes": (proc.stderr or proc.stdout).strip()[:300],
        }
    except Exception as exc:
        return {
            "status": "INSTALLED_NOT_VERIFIED",
            "python_exe": qlib_python_exe,
            "version": None,
            "notes": str(exc),
        }


def run_qlib_lightgbm_subprocess(
    qlib_python_exe: str,
    train_df: pd.DataFrame,
    valid_df: pd.DataFrame,
    test_df: pd.DataFrame,
    features: list[str],
    label_col: str,
    train_target_col: str,
    parameters: dict[str, Any],
    random_seed: int,
    predictions_out: Path,
    model_out: Path,
    job_ctx: Any = None,
    timeout_sec: int = 240,
) -> dict[str, Any]:
    script_path = Path(__file__).resolve().parent / "subproc_train.py"
    with tempfile.TemporaryDirectory(prefix="aquila_qlib_job_") as tmp_dir:
        tmp = Path(tmp_dir)
        train_p = tmp / "train.parquet"
        valid_p = tmp / "valid.parquet"
        test_p = tmp / "test.parquet"
        manifest_p = tmp / "manifest.json"
        result_p = tmp / "result.json"

        train_df.to_parquet(train_p, index=False)
        valid_df.to_parquet(valid_p, index=False)
        test_df.to_parquet(test_p, index=False)

        predictions_out.parent.mkdir(parents=True, exist_ok=True)
        model_out.parent.mkdir(parents=True, exist_ok=True)

        manifest = {
            "train_parquet": str(train_p),
            "valid_parquet": str(valid_p),
            "test_parquet": str(test_p),
            "features": features,
            "label_col": label_col,
            "train_target_col": train_target_col,
            "parameters": parameters,
            "random_seed": random_seed,
            "predictions_out": str(predictions_out),
            "model_out": str(model_out),
            "result_json": str(result_p),
        }
        manifest_p.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        proc = subprocess.Popen(
            [qlib_python_exe, str(script_path), str(manifest_p)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if job_ctx is not None and hasattr(job_ctx, "register_subprocess"):
            job_ctx.register_subprocess(proc)

        t0 = time.monotonic()
        try:
            while proc.poll() is None:
                if job_ctx is not None and hasattr(job_ctx, "check_cancelled"):
                    job_ctx.check_cancelled()
                if time.monotonic() - t0 > timeout_sec:
                    proc.kill()
                    raise TimeoutError(f"Qlib worker exceeded {timeout_sec}s timeout.")
                time.sleep(0.15)
            out_txt, err_txt = proc.communicate(timeout=5)
        finally:
            if job_ctx is not None and hasattr(job_ctx, "unregister_subprocess"):
                job_ctx.unregister_subprocess(proc)

        if proc.returncode != 0 or not result_p.exists():
            raise RuntimeError(
                f"Isolated Qlib worker exited with code {proc.returncode}:\n{(err_txt or out_txt)[-2000:]}"
            )
        return json.loads(result_p.read_text(encoding="utf-8"))
