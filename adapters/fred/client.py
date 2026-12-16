from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
import httpx

MACRO_SERIES_CATALOG: dict[str, dict[str, str]] = {
    "DFF": {"title": "Federal Funds Effective Rate", "unit": "Percent", "frequency": "Daily"},
    "DGS10": {"title": "Market Yield on U.S. Treasury Securities at 10-Year Constant Maturity", "unit": "Percent", "frequency": "Daily"},
    "DGS2": {"title": "Market Yield on U.S. Treasury Securities at 2-Year Constant Maturity", "unit": "Percent", "frequency": "Daily"},
    "UNRATE": {"title": "Unemployment Rate", "unit": "Percent", "frequency": "Monthly"},
    "CPIAUCSL": {"title": "Consumer Price Index for All Urban Consumers: All Items", "unit": "Index 1982-1984=100", "frequency": "Monthly"},
    "PCEPI": {"title": "Personal Consumption Expenditures: Chain-type Price Index", "unit": "Index 2017=100", "frequency": "Monthly"},
    "GDPC1": {"title": "Real Gross Domestic Product", "unit": "Billions of Chained 2017 Dollars", "frequency": "Quarterly"},
    "VIXCLS": {"title": "CBOE Volatility Index: VIX", "unit": "Index", "frequency": "Daily"},
}


class FredClient:
    """
    FRED / ALFRED macroeconomic data adapter.
    - When `api_key` is configured, uses official `api.stlouisfed.org/fred/series/observations`
      supporting historical ALFRED `realtime_start` / `realtime_end` vintages.
    - When `api_key` is empty, fetches official St. Louis Fed `fredgraph.csv` public series
      and tags observations with `vintage_date = retrieval_date` so historical revision boundaries stay explicit.
    """

    API_URL = "https://api.stlouisfed.org/fred/series/observations"
    PUBLIC_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"

    def __init__(self, bronze_dir: Path, api_key: str = "", timeout: float = 20.0) -> None:
        self.bronze_dir = bronze_dir
        self.bronze_dir.mkdir(parents=True, exist_ok=True)
        self.api_key = api_key.strip()
        self.timeout = timeout

    def fetch_series(
        self,
        series_id: str,
        vintage_date: date | None = None,
        start_date: date = date(2018, 1, 1),
    ) -> tuple[list[dict[str, Any]], Path, str]:
        sid = series_id.strip().upper()
        meta = MACRO_SERIES_CATALOG.get(
            sid, {"title": sid, "unit": "Index/Rate", "frequency": "Periodic"}
        )
        effective_vintage = vintage_date or datetime.now(timezone.utc).date()

        if self.api_key:
            params = {
                "series_id": sid,
                "api_key": self.api_key,
                "file_type": "json",
                "observation_start": start_date.isoformat(),
                "realtime_start": effective_vintage.isoformat(),
                "realtime_end": effective_vintage.isoformat(),
            }
            source_url = f"{self.API_URL}?series_id={sid}&realtime_end={effective_vintage.isoformat()}"
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                resp = client.get(self.API_URL, params=params)
                resp.raise_for_status()
                payload = resp.json()
            bronze_path = self.bronze_dir / f"fred_{sid}_{effective_vintage.isoformat()}.json"
            bronze_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

            rows: list[dict[str, Any]] = []
            for obs in payload.get("observations", []):
                raw_val = obs.get("value", ".")
                if raw_val in (".", "", None):
                    continue
                try:
                    val = Decimal(str(raw_val))
                except InvalidOperation:
                    continue
                obs_dt = date.fromisoformat(obs["date"])
                rt_start = date.fromisoformat(obs.get("realtime_start", effective_vintage.isoformat()))
                rt_end = date.fromisoformat(obs.get("realtime_end", effective_vintage.isoformat()))
                rows.append(
                    {
                        "series_id": sid,
                        "series_title": meta["title"],
                        "observation_date": obs_dt,
                        "value": val,
                        "unit": meta["unit"],
                        "frequency": meta["frequency"],
                        "realtime_start": rt_start,
                        "realtime_end": rt_end,
                        "vintage_date": rt_start,
                        "source_url": source_url,
                    }
                )
            return rows, bronze_path, source_url

        # Public St. Louis Fed CSV endpoint (vintage explicitly stamped as current retrieval date)
        source_url = f"{self.PUBLIC_CSV_URL}?id={sid}&cosd={start_date.isoformat()}"
        bronze_path = self.bronze_dir / f"fred_csv_{sid}_{effective_vintage.isoformat()}.csv"
        csv_text: str | None = None
        if bronze_path.exists() and bronze_path.stat().st_size > 32:
            csv_text = bronze_path.read_text(encoding="utf-8")

        if csv_text is None:
            import time

            last_err: Exception | None = None
            for attempt in range(3):
                try:
                    with httpx.Client(
                        timeout=self.timeout,
                        follow_redirects=True,
                        headers={"User-Agent": "AQUILA-Research-Workstation/1.0"},
                    ) as client:
                        resp = client.get(
                            self.PUBLIC_CSV_URL, params={"id": sid, "cosd": start_date.isoformat()}
                        )
                        resp.raise_for_status()
                        csv_text = resp.text
                        break
                except Exception as exc:
                    last_err = exc
                    time.sleep(0.6 * (2**attempt))
            if csv_text is None:
                raise RuntimeError(f"FRED fetch failed for '{sid}' after 3 retries: {last_err}")
            bronze_path.write_text(csv_text, encoding="utf-8")

        reader = csv.DictReader(io.StringIO(csv_text))
        rows = []
        for record in reader:
            dt_str = record.get("observation_date") or record.get("DATE")
            raw_val = record.get(sid)
            if not dt_str or raw_val in (None, "", "."):
                continue
            try:
                obs_dt = date.fromisoformat(dt_str[:10])
                val = Decimal(str(raw_val))
            except (ValueError, InvalidOperation):
                continue
            if obs_dt < start_date:
                continue
            rows.append(
                {
                    "series_id": sid,
                    "series_title": meta["title"],
                    "observation_date": obs_dt,
                    "value": val,
                    "unit": meta["unit"],
                    "frequency": meta["frequency"],
                    "realtime_start": effective_vintage,
                    "realtime_end": effective_vintage,
                    "vintage_date": effective_vintage,
                    "source_url": source_url,
                }
            )
        return rows, bronze_path, source_url
