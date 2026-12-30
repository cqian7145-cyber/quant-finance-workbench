from __future__ import annotations

import calendar
import csv
import io
import json
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
import httpx

# Statutory / conservative publication release lags (calendar days AFTER period end)
# used when public CSV fallback is active (no ALFRED API key) so historical PIT queries:
# 1) Never leak current-month macro prints before official BLS/BEA release dates!
# 2) Remain queryable across historical `as_of_date` cutoffs instead of returning empty sets!
MACRO_SERIES_CATALOG: dict[str, dict[str, Any]] = {
    "DFF": {
        "title": "Federal Funds Effective Rate",
        "unit": "Percent",
        "frequency": "Daily",
        "conservative_release_lag_days": 1,
    },
    "DGS10": {
        "title": "Market Yield on U.S. Treasury Securities at 10-Year Constant Maturity",
        "unit": "Percent",
        "frequency": "Daily",
        "conservative_release_lag_days": 1,
    },
    "DGS2": {
        "title": "Market Yield on U.S. Treasury Securities at 2-Year Constant Maturity",
        "unit": "Percent",
        "frequency": "Daily",
        "conservative_release_lag_days": 1,
    },
    "VIXCLS": {
        "title": "CBOE Volatility Index: VIX",
        "unit": "Index",
        "frequency": "Daily",
        "conservative_release_lag_days": 0,
    },
    "UNRATE": {
        "title": "Unemployment Rate",
        "unit": "Percent",
        "frequency": "Monthly",
        "conservative_release_lag_days": 10,  # BLS Employment Situation: first Friday after reference month end
    },
    "CPIAUCSL": {
        "title": "Consumer Price Index for All Urban Consumers: All Items",
        "unit": "Index 1982-1984=100",
        "frequency": "Monthly",
        "conservative_release_lag_days": 18,  # BLS CPI: ~12-16 days after reference month end
    },
    "PCEPI": {
        "title": "Personal Consumption Expenditures: Chain-type Price Index",
        "unit": "Index 2017=100",
        "frequency": "Monthly",
        "conservative_release_lag_days": 32,  # BEA PCE: ~last week of following month
    },
    "GDPC1": {
        "title": "Real Gross Domestic Product",
        "unit": "Billions of Chained 2017 Dollars",
        "frequency": "Quarterly",
        "conservative_release_lag_days": 32,  # BEA Advance GDP: ~30 days after quarter end
    },
}


def estimate_macro_available_date(obs_date: date, frequency: str, lag_days: int) -> date:
    """
    FRED timestamps monthly/quarterly observations on the FIRST day of the reference period
    (e.g. `2024-03-01` for March 2024 CPI, `2024-01-01` for Q1 2024 GDP).
    Converts `obs_date` to the true end of the reference period + `lag_days` so a March 5 decision
    NEVER sees March CPI or Q1 GDP before official release!
    """
    freq = frequency.strip().upper()
    if freq.startswith("MONTH"):
        last_day = calendar.monthrange(obs_date.year, obs_date.month)[1]
        period_end = date(obs_date.year, obs_date.month, last_day)
    elif freq.startswith("QUART"):
        # Q1 starts Jan (end Mar 31), Q2 Apr (end Jun 30), Q3 Jul (end Sep 30), Q4 Oct (end Dec 31)
        q_end_month = min(12, ((obs_date.month - 1) // 3 + 1) * 3)
        last_day = calendar.monthrange(obs_date.year, q_end_month)[1]
        period_end = date(obs_date.year, q_end_month, last_day)
    else:
        period_end = obs_date
    return period_end + timedelta(days=max(0, lag_days))


class FredClient:
    """
    FRED / ALFRED macroeconomic data adapter.
    - When `api_key` is configured, uses official `api.stlouisfed.org/fred/series/observations`
      fetching full historical ALFRED revision chains (`realtime_start=start_date`, `realtime_end=effective_vintage`)
      so every initial release and subsequent revision vintage is preserved for exact PIT replay!
    - When `api_key` is empty, fetches official St. Louis Fed `fredgraph.csv` public series and computes
      statutory period-end + conservative release-lag `vintage_date` (`ESTIMATED_RELEASE_LAG` policy),
      preventing look-ahead bias while keeping historical `as_of_date` queries operational without an API key.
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
            sid,
            {
                "title": sid,
                "unit": "Index/Rate",
                "frequency": "Periodic",
                "conservative_release_lag_days": 15,
            },
        )
        today_utc = datetime.now(timezone.utc).date()
        effective_end_vintage = vintage_date or today_utc

        if self.api_key:
            # Fetch full ALFRED revision history from start_date through effective_end_vintage!
            rt_start_param = vintage_date.isoformat() if vintage_date else start_date.isoformat()
            params = {
                "series_id": sid,
                "api_key": self.api_key,
                "file_type": "json",
                "observation_start": start_date.isoformat(),
                "realtime_start": rt_start_param,
                "realtime_end": effective_end_vintage.isoformat(),
            }
            source_url = (
                f"{self.API_URL}?series_id={sid}&realtime_start={rt_start_param}"
                f"&realtime_end={effective_end_vintage.isoformat()}"
            )
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                resp = client.get(self.API_URL, params=params)
                resp.raise_for_status()
                payload = resp.json()
            bronze_path = self.bronze_dir / f"alfred_{sid}_{rt_start_param}_{effective_end_vintage.isoformat()}.json"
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
                rt_start = date.fromisoformat(obs.get("realtime_start", effective_end_vintage.isoformat()))
                rt_end = date.fromisoformat(obs.get("realtime_end", effective_end_vintage.isoformat()))
                # Enforce statutory release lag floor even if ALFRED realtime_start equals reference period start
                min_avail = estimate_macro_available_date(
                    obs_dt, str(meta["frequency"]), int(meta["conservative_release_lag_days"])
                )
                eff_vint = max(rt_start, min_avail)
                rows.append(
                    {
                        "series_id": sid,
                        "series_title": str(meta["title"]),
                        "observation_date": obs_dt,
                        "value": val,
                        "unit": str(meta["unit"]),
                        "frequency": str(meta["frequency"]),
                        "realtime_start": rt_start,
                        "realtime_end": rt_end,
                        "vintage_date": eff_vint,
                        "release_at": datetime.combine(eff_vint, datetime.min.time(), tzinfo=timezone.utc),
                        "source_url": source_url,
                    }
                )
            return rows, bronze_path, source_url

        # Public St. Louis Fed CSV endpoint with statutory period-end + release-lag PIT schedule
        # Note: URL fragment `#vintage_mode=ESTIMATED_RELEASE_LAG` documents that unrevised public CSV
        # applies conservative statutory release lag rather than ALFRED archival revision snapshots.
        source_url = (
            f"{self.PUBLIC_CSV_URL}?id={sid}&cosd={start_date.isoformat()}#vintage_mode=ESTIMATED_RELEASE_LAG"
        )
        bronze_path = self.bronze_dir / f"fred_csv_{sid}_{today_utc.isoformat()}.csv"
        csv_text: str | None = None
        if bronze_path.exists() and bronze_path.stat().st_size > 32:
            csv_text = bronze_path.read_text(encoding="utf-8")

        if csv_text is None:
            last_err: Exception | None = None
            for attempt in range(3):
                try:
                    with httpx.Client(
                        timeout=self.timeout,
                        follow_redirects=True,
                        headers={"User-Agent": "AQUILA-Research-Workstation/1.3"},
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
        lag_days = int(meta["conservative_release_lag_days"])
        freq_str = str(meta["frequency"])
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

            est_avail_dt = (
                vintage_date
                if vintage_date is not None
                else estimate_macro_available_date(obs_dt, freq_str, lag_days)
            )
            if est_avail_dt > today_utc and vintage_date is None:
                est_avail_dt = today_utc

            rows.append(
                {
                    "series_id": sid,
                    "series_title": str(meta["title"]),
                    "observation_date": obs_dt,
                    "value": val,
                    "unit": str(meta["unit"]),
                    "frequency": freq_str,
                    "realtime_start": est_avail_dt,
                    "realtime_end": today_utc,
                    "vintage_date": est_avail_dt,
                    "release_at": datetime.combine(est_avail_dt, datetime.min.time(), tzinfo=timezone.utc),
                    "source_url": source_url,
                }
            )
        return rows, bronze_path, source_url
