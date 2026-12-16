from __future__ import annotations

from datetime import date
from typing import Any
import httpx
from adapters.openbb.mapper import map_openbb_historical_bars


class OpenBBClient:
    """Calls local OpenBB REST server dynamically based on discovered OpenAPI routes."""

    def __init__(self, base_url: str = "http://127.0.0.1:6900", timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def get_openapi_paths(self) -> set[str]:
        with httpx.Client(timeout=3.0) as client:
            resp = client.get(f"{self.base_url}/openapi.json")
            resp.raise_for_status()
            return set((resp.json().get("paths") or {}).keys())

    def fetch_daily_bars(
        self,
        symbol: str,
        start_date: date,
        provider: str = "yfinance",
    ) -> list[dict[str, Any]]:
        paths = self.get_openapi_paths()
        # Support both V5 provider-namespaced routes and V4 legacy routes if verified in /openapi.json
        candidate_routes = [
            f"/api/v1/{provider}/equity/price/historical",
            "/api/v1/equity/price/historical",
        ]
        chosen = next((r for r in candidate_routes if r in paths), None)
        if chosen is None:
            raise RuntimeError("OpenBB OpenAPI schema does not expose an equity historical price route.")

        params: dict[str, Any] = {"symbol": symbol.upper(), "start_date": start_date.isoformat()}
        if chosen == "/api/v1/equity/price/historical":
            params["provider"] = provider

        with httpx.Client(timeout=self.timeout) as client:
            resp = client.get(f"{self.base_url}{chosen}", params=params)
            resp.raise_for_status()
            payload = resp.json()
        return map_openbb_historical_bars(symbol=symbol.upper(), payload=payload, provider=provider)
