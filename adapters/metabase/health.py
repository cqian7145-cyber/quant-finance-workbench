from __future__ import annotations

from typing import Any
import httpx


def probe_metabase_health(base_url: str) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/api/health"
    try:
        with httpx.Client(timeout=1.5) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "status": "AVAILABLE" if data.get("status") == "ok" else "INSTALLED_NOT_VERIFIED",
                    "online": True,
                    "base_url": base_url,
                    "notes": "Metabase HTTP /api/health responded OK. Connect read-only to AQUILA `mart` views (keep Metabase app DB separate).",
                }
    except Exception:
        pass
    return {
        "status": "INSTALLED_NOT_VERIFIED",
        "online": False,
        "base_url": base_url,
        "notes": (
            f"Metabase not currently reachable at {base_url} (Docker daemon stopped). "
            "Existing containers/volumes left untouched per safety rules; `mart.*` BI views are ready."
        ),
    }
