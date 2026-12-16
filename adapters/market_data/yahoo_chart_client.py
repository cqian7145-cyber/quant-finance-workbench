from __future__ import annotations

import json
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo
import httpx


NY_TZ = ZoneInfo("America/New_York")


class YahooChartDailyAdapter:
    """
    Fetches historical US daily OHLCV + Corporate Actions (splits & dividends) from
    Yahoo Finance v8 chart JSON endpoint (same public source used by Qlib US collector).
    - Converts UTC epoch timestamps to `America/New_York` exchange local trading dates
      (never naive UTC date truncation!).
    - Preserves `open_raw..close_raw` (split-adjusted quote) alongside `adjusted_close` (total-return adjclose).
    - Extracts corporate actions (`DIVIDEND`, `SPLIT`) for `market.corporate_actions`.
    """

    BASE_URL = "https://query1.finance.yahoo.com/v8/finance/chart"

    def __init__(self, bronze_dir: Path, timeout: float = 20.0) -> None:
        self.bronze_dir = bronze_dir
        self.bronze_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout

    @staticmethod
    def to_yahoo_symbol(symbol: str) -> str:
        # BRK-B is already Yahoo format (BRK-B)
        return symbol.strip().upper().replace(".", "-")

    def fetch_daily_bars_and_actions(
        self,
        symbol: str,
        start_date: date = date(2020, 1, 1),
        end_date: date | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Path, str]:
        ysym = self.to_yahoo_symbol(symbol)
        p1 = int(datetime(start_date.year, start_date.month, start_date.day, tzinfo=timezone.utc).timestamp())
        end_dt = end_date or datetime.now(timezone.utc).date()
        p2 = int(datetime(end_dt.year, end_dt.month, end_dt.day, 23, 59, 59, tzinfo=timezone.utc).timestamp())

        url = f"{self.BASE_URL}/{ysym}"
        params = {
            "period1": p1,
            "period2": p2,
            "interval": "1d",
            "events": "div,splits",
            "includeAdjustedClose": "true",
        }
        source_url = f"{url}?period1={p1}&period2={p2}&interval=1d&events=div,splits"

        bronze_path = self.bronze_dir / f"yahoo_chart_{symbol.upper()}_{start_date.isoformat()}_{end_dt.isoformat()}.json"
        payload: dict[str, Any] | None = None
        if bronze_path.exists() and (time.time() - bronze_path.stat().st_mtime) < 3600 * 6:
            payload = json.loads(bronze_path.read_text(encoding="utf-8"))

        if payload is None:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/json",
            }
            last_err: Exception | None = None
            for attempt in range(3):
                try:
                    with httpx.Client(timeout=self.timeout, headers=headers, follow_redirects=True) as client:
                        resp = client.get(url, params=params)
                        if resp.status_code in (429, 500, 502, 503, 504):
                            time.sleep(0.7 * (2**attempt))
                            continue
                        resp.raise_for_status()
                        payload = resp.json()
                        break
                except Exception as exc:
                    last_err = exc
                    time.sleep(0.6 * (2**attempt))
            if payload is None:
                raise RuntimeError(f"Yahoo chart fetch failed for '{symbol}' after 3 retries: {last_err}")
            bronze_path.write_text(json.dumps(payload), encoding="utf-8")

        results = (payload.get("chart") or {}).get("result") or []
        if not results:
            raise RuntimeError(f"Yahoo chart feed returned empty result for '{symbol}'.")

        res0 = results[0]
        meta = res0.get("meta") or {}
        currency = str(meta.get("currency") or "USD").upper()[:3]
        timestamps = res0.get("timestamp") or []
        indicators = res0.get("indicators") or {}
        quotes = (indicators.get("quote") or [{}])[0]
        adj_list = ((indicators.get("adjclose") or [{}])[0]).get("adjclose") or []

        opens = quotes.get("open") or []
        highs = quotes.get("high") or []
        lows = quotes.get("low") or []
        closes = quotes.get("close") or []
        volumes = quotes.get("volume") or []

        bars: list[dict[str, Any]] = []
        for idx, ts in enumerate(timestamps):
            o = opens[idx] if idx < len(opens) else None
            h = highs[idx] if idx < len(highs) else None
            low = lows[idx] if idx < len(lows) else None
            c = closes[idx] if idx < len(closes) else None
            if o is None or h is None or low is None or c is None:
                continue
            vol = volumes[idx] if (idx < len(volumes) and volumes[idx] is not None) else 0
            adj_c = adj_list[idx] if (idx < len(adj_list) and adj_list[idx] is not None) else c

            # Convert UTC epoch to America/New_York exchange local date!
            dt_utc = datetime.fromtimestamp(int(ts), tz=timezone.utc)
            trade_dt = dt_utc.astimezone(NY_TZ).date()
            if trade_dt < start_date or trade_dt > end_dt:
                continue

            open_d = Decimal(f"{float(o):.8f}")
            high_d = Decimal(f"{float(h):.8f}")
            low_d = Decimal(f"{float(low):.8f}")
            close_d = Decimal(f"{float(c):.8f}")
            adj_d = Decimal(f"{float(adj_c):.8f}")
            # Clamp minor floating rounding noise so high >= max(open, close, low)
            high_d = max(high_d, open_d, close_d, low_d)
            low_d = min(low_d, open_d, close_d, high_d)

            bars.append(
                {
                    "symbol": symbol.upper(),
                    "trade_date": trade_dt,
                    "interval": "1d",
                    "open_raw": open_d,
                    "high_raw": high_d,
                    "low_raw": low_d,
                    "close_raw": close_d,
                    "adjusted_close": adj_d,
                    "volume": max(0, int(vol)),
                    "currency": currency,
                    "adjustment_method": "SPLIT_ADJUSTED",
                    "session_type": "REGULAR",
                    "delay_status": "EOD_DELAYED",
                    "source_name": "yahoo_chart_eod",
                    "source_timestamp": dt_utc,
                }
            )

        events = res0.get("events") or {}
        actions: list[dict[str, Any]] = []
        for _, div_item in (events.get("dividends") or {}).items():
            dts = div_item.get("date")
            amt = div_item.get("amount")
            if dts and amt is not None:
                ex_dt = datetime.fromtimestamp(int(dts), tz=timezone.utc).astimezone(NY_TZ).date()
                actions.append(
                    {
                        "action_type": "DIVIDEND",
                        "ex_date": ex_dt,
                        "cash_amount": Decimal(f"{float(amt):.8f}"),
                        "ratio": None,
                        "currency": currency,
                        "source_url": source_url,
                    }
                )
        for _, sp_item in (events.get("splits") or {}).items():
            dts = sp_item.get("date")
            num = sp_item.get("numerator")
            den = sp_item.get("denominator")
            if dts and num and den and float(den) > 0:
                ex_dt = datetime.fromtimestamp(int(dts), tz=timezone.utc).astimezone(NY_TZ).date()
                ratio = float(num) / float(den)
                actions.append(
                    {
                        "action_type": "SPLIT",
                        "ex_date": ex_dt,
                        "cash_amount": None,
                        "ratio": Decimal(f"{ratio:.8f}"),
                        "currency": currency,
                        "source_url": source_url,
                    }
                )

        bars.sort(key=lambda b: b["trade_date"])
        return bars, actions, bronze_path, source_url
