from __future__ import annotations

import time
from typing import Any
import jwt


def build_metabase_guest_embed_url(
    base_url: str,
    secret_key: str,
    dashboard_id: int,
    params: dict[str, Any] | None = None,
    expiry_minutes: int = 10,
) -> str:
    if not secret_key:
        raise ValueError("METABASE_EMBED_SECRET is not configured.")
    payload = {
        "resource": {"dashboard": int(dashboard_id)},
        "params": params or {},
        "exp": round(time.time()) + (expiry_minutes * 60),
    }
    token = jwt.encode(payload, secret_key, algorithm="HS256")
    return f"{base_url.rstrip('/')}/embed/dashboard/{token}#bordered=true&titled=true"
