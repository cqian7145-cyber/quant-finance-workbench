from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from adapters.fred.vintage import filter_macro_point_in_time
from app.api.v1.endpoints.deps import compute_technical_indicators, us_market_session_info
from app.db.session import get_db
from app.models.entities import CorporateAction, DailyBar, MacroObservation, Security
from app.services.data_pipeline import resolve_security

router = APIRouter()


@router.get("/market/overview")
def get_market_overview(db: Session = Depends(get_db)) -> dict[str, Any]:
    benchmarks: list[dict[str, Any]] = []
    for sym in ("SPY", "QQQ", "DIA", "IWM"):
        sec = db.scalar(select(Security).where(Security.canonical_symbol == sym))
        if not sec:
            continue
        bars = db.scalars(
            select(DailyBar)
            .where(DailyBar.security_id == sec.security_id)
            .order_by(desc(DailyBar.trade_date))
            .limit(22)
        ).all()
        if bars:
            c0 = float(bars[0].close_raw or 0.0)
            c1 = float(bars[1].close_raw or c0) if len(bars) > 1 else c0
            c20 = float(bars[-1].close_raw or c0)
            benchmarks.append(
                {
                    "symbol": sym,
                    "name": sec.company_name,
                    "close": round(c0, 2),
                    "change_1d": round((c0 / c1) - 1.0, 6) if c1 > 0 else 0.0,
                    "change_20d": round((c0 / c20) - 1.0, 6) if c20 > 0 else 0.0,
                    "trade_date": bars[0].trade_date.isoformat(),
                    "currency": bars[0].currency,
                    "delay_status": bars[0].delay_status,
                    "source_name": bars[0].source_name,
                }
            )
        else:
            benchmarks.append(
                {
                    "symbol": sym,
                    "name": sec.company_name,
                    "close": None,
                    "change_1d": None,
                    "change_20d": None,
                    "trade_date": None,
                    "currency": "USD",
                    "delay_status": "NOT_INGESTED",
                    "source_name": None,
                }
            )

    macro_cards: list[dict[str, Any]] = []
    for sid in ("DFF", "DGS10", "DGS2", "UNRATE", "CPIAUCSL", "PCEPI", "GDPC1", "VIXCLS"):
        obs = db.scalars(
            select(MacroObservation)
            .where(MacroObservation.series_id == sid)
            .order_by(desc(MacroObservation.observation_date), desc(MacroObservation.vintage_date))
            .limit(2)
        ).all()
        if obs:
            v0 = float(obs[0].value) if obs[0].value is not None else None
            v1 = float(obs[1].value) if (len(obs) > 1 and obs[1].value is not None) else None
            src_url = obs[0].source_url or ""
            vintage_mode = "ESTIMATED_RELEASE_LAG" if "ESTIMATED_RELEASE_LAG" in src_url else "ALFRED_VINTAGE"
            macro_cards.append(
                {
                    "series_id": sid,
                    "title": obs[0].series_title or sid,
                    "latest_value": round(v0, 4) if v0 is not None else None,
                    "previous_value": round(v1, 4) if v1 is not None else None,
                    "unit": obs[0].unit,
                    "frequency": obs[0].frequency,
                    "observation_date": obs[0].observation_date.isoformat(),
                    "vintage_date": obs[0].vintage_date.isoformat(),
                    "vintage_mode": vintage_mode,
                    "source_url": obs[0].source_url,
                }
            )
        else:
            macro_cards.append(
                {
                    "series_id": sid,
                    "title": sid,
                    "latest_value": None,
                    "previous_value": None,
                    "unit": None,
                    "frequency": None,
                    "observation_date": None,
                    "vintage_date": None,
                    "vintage_mode": None,
                    "source_url": None,
                }
            )

    return {
        "market_session": us_market_session_info(),
        "benchmarks": benchmarks,
        "macro_indicators": macro_cards,
    }


@router.get("/market/bars/{symbol}")
def get_market_bars(
    symbol: str,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=400, ge=10, le=2500),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sec = resolve_security(db, symbol)
    stmt = select(DailyBar).where(DailyBar.security_id == sec.security_id)
    if start_date:
        stmt = stmt.where(DailyBar.trade_date >= start_date)
    if end_date:
        stmt = stmt.where(DailyBar.trade_date <= end_date)
    rows = db.scalars(stmt.order_by(desc(DailyBar.trade_date)).limit(limit)).all()
    if not rows:
        return {
            "security_id": sec.security_id,
            "symbol": sec.canonical_symbol,
            "company_name": sec.company_name,
            "currency": sec.currency,
            "status": "EMPTY",
            "bars": [],
            "corporate_actions": [],
        }

    ordered = list(reversed(rows))
    df = pd.DataFrame(
        [
            {
                "time": b.trade_date.isoformat(),
                "open": float(b.open_raw or 0.0),
                "high": float(b.high_raw or 0.0),
                "low": float(b.low_raw or 0.0),
                "close": float(b.close_raw or 0.0),
                "adjusted_close": float(b.adjusted_close or b.close_raw or 0.0),
                "volume": int(b.volume or 0),
            }
            for b in ordered
        ]
    )
    df = compute_technical_indicators(df)
    df = df.replace({np.nan: None})

    actions = db.scalars(
        select(CorporateAction)
        .where(CorporateAction.security_id == sec.security_id)
        .order_by(desc(CorporateAction.ex_date))
        .limit(30)
    ).all()

    last_bar = ordered[-1]
    return {
        "security_id": sec.security_id,
        "symbol": sec.canonical_symbol,
        "company_name": sec.company_name,
        "currency": last_bar.currency,
        "interval": last_bar.interval,
        "adjustment_method": last_bar.adjustment_method,
        "session_type": last_bar.session_type,
        "delay_status": last_bar.delay_status,
        "source_name": last_bar.source_name,
        "last_trade_date": last_bar.trade_date.isoformat(),
        "ingested_at": last_bar.ingested_at.isoformat() if last_bar.ingested_at else None,
        "tradingview_attribution": "Charts powered by TradingView Lightweight Charts (Apache-2.0)",
        "bars": df.to_dict(orient="records"),
        "corporate_actions": [
            {
                "action_type": a.action_type,
                "ex_date": a.ex_date.isoformat() if a.ex_date else None,
                "ratio": float(a.ratio) if a.ratio is not None else None,
                "cash_amount": float(a.cash_amount) if a.cash_amount is not None else None,
                "currency": a.currency,
            }
            for a in actions
        ],
    }


@router.get("/market/macro")
def get_macro_series_endpoint(
    series_id: str = "DGS10",
    as_of_date: date | None = None,
    limit: int = Query(default=250, ge=5, le=2000),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    sid = series_id.strip().upper()
    rows = db.scalars(
        select(MacroObservation)
        .where(MacroObservation.series_id == sid)
        .order_by(MacroObservation.observation_date.asc())
    ).all()
    if not rows:
        return {"series_id": sid, "observations": [], "status": "EMPTY"}

    cutoff = as_of_date or datetime.now(timezone.utc).date()
    raw_list = [
        {
            "series_id": r.series_id,
            "series_title": r.series_title,
            "observation_date": r.observation_date,
            "value": float(r.value) if r.value is not None else None,
            "unit": r.unit,
            "frequency": r.frequency,
            "vintage_date": r.vintage_date,
            "source_url": r.source_url,
        }
        for r in rows
    ]
    pit = filter_macro_point_in_time(raw_list, cutoff)[-limit:]
    src_sample = rows[-1].source_url or ""
    vintage_mode = "ESTIMATED_RELEASE_LAG" if "ESTIMATED_RELEASE_LAG" in src_sample else "ALFRED_VINTAGE"
    return {
        "series_id": sid,
        "title": rows[-1].series_title or sid,
        "unit": rows[-1].unit,
        "frequency": rows[-1].frequency,
        "as_of_date": cutoff.isoformat(),
        "vintage_mode": vintage_mode,
        "observations": [
            {
                "date": p["observation_date"].isoformat(),
                "value": p["value"],
                "vintage_date": p["vintage_date"].isoformat(),
                "source_url": p["source_url"],
            }
            for p in pit
        ],
    }
