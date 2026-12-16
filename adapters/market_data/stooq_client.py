from __future__ import annotations

import csv
import io
from datetime import date, datetime, time as dtime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
import httpx


class StooqDailyBarAdapter:
    """
    Fetches US end-of-day (EOD) daily OHLCV bars from Stooq (`{symbol}.us`),
    saves raw CSV to Bronze storage, and normalizes timestamps & adjustment metadata.
    Note: Stooq historical US daily bars are adjusted for stock splits (`SPLIT_ADJUSTED`)
    and are EOD delayed (`EOD_DELAYED`).
    """

    BASE_URL = "https://stooq.com/q/d/l/"

    def __init__(self, bronze_dir: Path, timeout: float = 20.0) -> None:
        self.bronze_dir = bronze_dir
        self.bronze_dir.mkdir(parents=True, exist_ok=True)
        self.timeout = timeout

    @staticmethod
    def to_stooq_ticker(symbol: str) -> str:
        # BRK-B -> brk-b.us
        clean = symbol.strip().lower().replace(".", "-")
        return f"{clean}.us"

    def fetch_daily_bars(
        self,
        symbol: str,
        start_date: date = date(2019, 1, 1),
        end_date: date | None = None,
    ) -> tuple[list[dict[str, Any]], Path, str]:
        stooq_sym = self.to_stooq_ticker(symbol)
        d1 = start_date.strftime("%Y%m%d")
        d2 = (end_date or datetime.now(timezone.utc).date()).strftime("%Y%m%d")
        params = {"s": stooq_sym, "d1": d1, "d2": d2, "i": "d"}
        source_url = f"{self.BASE_URL}?s={stooq_sym}&d1={d1}&d2={d2}&i=d"

        with httpx.Client(
            timeout=self.timeout,
            follow_redirects=True,
            headers={"User-Agent": "AQUILA-Research-Workstation/1.0"},
        ) as client:
            resp = client.get(self.BASE_URL, params=params)
            resp.raise_for_status()
            csv_text = resp.text

        if "No data" in csv_text or "Date,Open,High,Low,Close" not in csv_text:
            raise RuntimeError(f"Stooq EOD returned no daily bars for symbol '{symbol}' ({stooq_sym}).")

        bronze_path = self.bronze_dir / f"stooq_{symbol.upper()}_{d1}_{d2}.csv"
        bronze_path.write_text(csv_text, encoding="utf-8")

        reader = csv.DictReader(io.StringIO(csv_text))
        bars: list[dict[str, Any]] = []
        for row in reader:
            try:
                trade_dt = date.fromisoformat(row["Date"][:10])
                open_p = Decimal(str(row["Open"]))
                high_p = Decimal(str(row["High"]))
                low_p = Decimal(str(row["Low"]))
                close_p = Decimal(str(row["Close"]))
                vol_raw = row.get("Volume")
                vol = int(float(vol_raw)) if vol_raw not in (None, "") else 0
            except (KeyError, ValueError, InvalidOperation):
                continue

            # Regular US session closes 16:00 America/New_York (~21:00 UTC)
            src_ts = datetime.combine(trade_dt, dtime(21, 0, 0), tzinfo=timezone.utc)
            bars.append(
                {
                    "symbol": symbol.upper(),
                    "trade_date": trade_dt,
                    "interval": "1d",
                    "open_raw": open_p,
                    "high_raw": high_p,
                    "low_raw": low_p,
                    "close_raw": close_p,
                    "adjusted_close": close_p,
                    "volume": vol,
                    "currency": "USD",
                    "adjustment_method": "SPLIT_ADJUSTED",
                    "session_type": "REGULAR",
                    "delay_status": "EOD_DELAYED",
                    "source_name": "stooq_eod",
                    "source_timestamp": src_ts,
                }
            )

        bars.sort(key=lambda b: b["trade_date"])
        return bars, bronze_path, source_url
