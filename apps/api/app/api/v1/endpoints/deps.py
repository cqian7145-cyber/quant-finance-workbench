from __future__ import annotations

from datetime import datetime, time as dtime, timezone
from typing import Any
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

from app.core.config import Settings

NY_TZ = ZoneInfo("America/New_York")


def get_active_settings() -> Settings:
    """Resolves settings via `app.api.v1.router.get_settings` so test monkeypatches propagate across all sub-routers."""
    from app.api.v1 import router as root_router

    return root_router.get_settings()


def us_market_session_info() -> dict[str, Any]:
    now_utc = datetime.now(timezone.utc)
    now_et = now_utc.astimezone(NY_TZ)
    weekday = now_et.weekday()
    t = now_et.time()
    if weekday >= 5:
        session = "CLOSED_WEEKEND"
    elif dtime(4, 0) <= t < dtime(9, 30):
        session = "PRE_MARKET"
    elif dtime(9, 30) <= t < dtime(16, 0):
        session = "REGULAR_TRADING"
    elif dtime(16, 0) <= t < dtime(20, 0):
        session = "AFTER_HOURS"
    else:
        session = "OVERNIGHT_CLOSED"
    return {
        "utc_now": now_utc.isoformat(),
        "new_york_now": now_et.isoformat(),
        "timezone_display": "America/New_York",
        "session_state": session,
        "live_trading_enabled": False,
        "data_feed_mode": "EOD_DELAYED_AND_OFFICIAL_FILINGS",
    }


def compute_technical_indicators(bars_df: pd.DataFrame) -> pd.DataFrame:
    df = bars_df.copy()
    c = df["close"].astype(float)
    df["sma_20"] = c.rolling(20, min_periods=20).mean()
    df["sma_60"] = c.rolling(60, min_periods=60).mean()
    df["ema_20"] = c.ewm(span=20, adjust=False).mean()

    delta = c.diff()
    gain = delta.clip(lower=0).rolling(14, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).rolling(14, min_periods=14).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi_14"] = 100.0 - (100.0 / (1.0 + rs))

    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]
    return df
