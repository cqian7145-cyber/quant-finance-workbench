from __future__ import annotations

from datetime import date, datetime, time as dtime, timezone
from decimal import Decimal
from typing import Any


def map_openbb_historical_bars(
    symbol: str,
    payload: dict[str, Any],
    provider: str,
) -> list[dict[str, Any]]:
    rows = payload.get("results") or []
    mapped: list[dict[str, Any]] = []
    for item in rows:
        raw_dt = str(item.get("date") or "")[:10]
        if not raw_dt:
            continue
        trade_dt = date.fromisoformat(raw_dt)
        close_val = Decimal(str(item.get("close")))
        mapped.append(
            {
                "symbol": symbol,
                "trade_date": trade_dt,
                "interval": "1d",
                "open_raw": Decimal(str(item.get("open", close_val))),
                "high_raw": Decimal(str(item.get("high", close_val))),
                "low_raw": Decimal(str(item.get("low", close_val))),
                "close_raw": close_val,
                "adjusted_close": Decimal(str(item.get("adj_close", close_val))),
                "volume": int(item.get("volume") or 0),
                "currency": "USD",
                "adjustment_method": "SPLIT_ADJUSTED",
                "session_type": "REGULAR",
                "delay_status": "PROVIDER_DELAYED",
                "source_name": f"openbb_{provider}",
                "source_timestamp": datetime.combine(trade_dt, dtime(21, 0, 0), tzinfo=timezone.utc),
            }
        )
    return mapped
