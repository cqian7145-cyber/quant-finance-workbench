from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any
import httpx


def probe_openbb_environment(base_url: str, python_exe: str) -> dict[str, Any]:
    result: dict[str, Any] = {
        "rest_online": False,
        "base_url": base_url,
        "python_exe": python_exe,
        "python_exists": Path(python_exe).exists(),
        "packages": [],
        "available_routes_count": 0,
        "sample_namespaces": [],
        "status": "NOT_INSTALLED",
        "notes": "",
    }

    # 1) Check live REST /openapi.json first
    try:
        with httpx.Client(timeout=2.0) as client:
            resp = client.get(f"{base_url.rstrip('/')}/openapi.json")
            if resp.status_code == 200:
                schema = resp.json()
                paths = list((schema.get("paths") or {}).keys())
                namespaces = sorted(
                    {p.strip("/").split("/")[2] for p in paths if len(p.strip("/").split("/")) >= 3}
                )
                result.update(
                    {
                        "rest_online": True,
                        "available_routes_count": len(paths),
                        "sample_namespaces": namespaces[:12],
                        "status": "AVAILABLE" if paths else "INSTALLED_NOT_VERIFIED",
                        "version": (schema.get("info") or {}).get("version", "REST-active"),
                        "notes": "OpenBB REST API reachable and OpenAPI schema verified.",
                    }
                )
                return result
    except Exception:
        pass

    # 2) Probe local OpenBB Conda Python packages without modifying environment
    if result["python_exists"]:
        try:
            proc = subprocess.run(
                [
                    python_exe,
                    "-c",
                    (
                        "import importlib.metadata as m; "
                        "pkgs = sorted([d.metadata['Name']+'=='+d.version for d in m.distributions() "
                        "if 'openbb' in (d.metadata['Name'] or '').lower()]); "
                        "print('|'.join(pkgs))"
                    ),
                ],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            pkgs = [p for p in proc.stdout.strip().split("|") if p]
            result["packages"] = pkgs
            has_providers = any(
                not any(core in p for core in ("openbb-core", "openbb-platform-api", "openbb-mcp-server"))
                for p in pkgs
            )
            result["version"] = pkgs[0].split("==")[-1] if pkgs else "unknown"
            result["status"] = "INSTALLED_NOT_VERIFIED"
            result["notes"] = (
                "OpenBB Python environment detected, REST server (port 6900) offline. "
                + (
                    "Provider extensions present."
                    if has_providers
                    else "No data provider extensions installed yet; AQUILA is using direct SEC/FRED/EOD adapters."
                )
            )
        except Exception as exc:
            result["status"] = "INSTALLED_NOT_VERIFIED"
            result["notes"] = f"OpenBB Python probe error: {exc}"

    return result
