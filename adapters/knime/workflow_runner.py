from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def probe_knime_workspace(workspace_path: str) -> dict[str, Any]:
    ws = Path(workspace_path)
    return {
        "status": "INSTALLED_NOT_VERIFIED" if ws.exists() else "NOT_INSTALLED",
        "workspace_path": workspace_path,
        "workspace_exists": ws.exists(),
        "exchange_protocol": "CSV / Parquet / PostgreSQL",
        "notes": (
            f"KNIME workspace found at '{workspace_path}'. "
            "Batch CLI automation license is not assumed; exchange data via Silver/Gold Parquet & CSV manifests."
            if ws.exists()
            else "KNIME workspace not detected."
        ),
    }


def export_knime_exchange_manifest(
    dataset_uri: str,
    dataset_version: str,
    export_dir: Path,
) -> Path:
    export_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = export_dir / f"knime_exchange_{dataset_version}.json"
    manifest = {
        "dataset_version": dataset_version,
        "input_parquet_uri": dataset_uri,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "instructions": "Read input_parquet_uri in KNIME Parquet Reader node; write cleaned output with version suffix.",
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path
