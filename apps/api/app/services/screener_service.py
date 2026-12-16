from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.security import validate_screener_rule
from app.models.entities import DailyBar, Dataset, FinancialFact, SavedScreener, Security


def compute_security_snapshot(db: Session, sec: Security) -> dict[str, Any]:
    bars = db.scalars(
        select(DailyBar)
        .where(DailyBar.security_id == sec.security_id)
        .order_by(desc(DailyBar.trade_date))
        .limit(65)
    ).all()

    latest_close: float | None = None
    latest_date: str | None = None
    source_name: str | None = None
    dollar_volume: float | None = None
    ret_20d: float | None = None
    ret_60d: float | None = None
    vol_20d: float | None = None

    if bars:
        latest_bar = bars[0]
        latest_close = float(latest_bar.close_raw or 0.0)
        latest_date = latest_bar.trade_date.isoformat()
        source_name = latest_bar.source_name
        recent_20 = bars[:20]
        dollar_volume = float(
            sum(float(b.close_raw or 0.0) * int(b.volume or 0) for b in recent_20) / len(recent_20)
        )
        if len(bars) > 20 and float(bars[20].adjusted_close or 0) > 0:
            ret_20d = (float(bars[0].adjusted_close) / float(bars[20].adjusted_close)) - 1.0
        if len(bars) > 60 and float(bars[60].adjusted_close or 0) > 0:
            ret_60d = (float(bars[0].adjusted_close) / float(bars[60].adjusted_close)) - 1.0
        if len(bars) >= 21:
            closes = [float(b.adjusted_close or b.close_raw or 0.0) for b in reversed(bars[:21])]
            rets = [(closes[i] / closes[i - 1]) - 1.0 for i in range(1, len(closes)) if closes[i - 1] > 0]
            if len(rets) >= 5:
                mean_r = sum(rets) / len(rets)
                var_r = sum((r - mean_r) ** 2 for r in rets) / (len(rets) - 1)
                vol_20d = math.sqrt(var_r) * math.sqrt(252.0)

    # Latest disclosed PIT facts
    facts = db.scalars(
        select(FinancialFact)
        .where(
            FinancialFact.security_id == sec.security_id,
            FinancialFact.canonical_metric.in_(
                ["revenue", "gross_profit", "net_income", "stockholders_equity", "shares_outstanding"]
            ),
        )
        .order_by(FinancialFact.period_end.asc(), FinancialFact.available_at.asc())
    ).all()

    by_m: dict[str, list[FinancialFact]] = {}
    for f in facts:
        if f.canonical_metric:
            by_m.setdefault(f.canonical_metric, []).append(f)

    def _annualized_flow(flist: list[FinancialFact]) -> float | None:
        if not flist:
            return None
        lf = flist[-1]
        val = float(lf.value)
        if lf.period_start and lf.period_end:
            days = (lf.period_end - lf.period_start).days
            if 70 <= days <= 115:
                return val * 4.0
        return val

    shares = float(by_m["shares_outstanding"][-1].value) if by_m.get("shares_outstanding") else None
    equity = float(by_m["stockholders_equity"][-1].value) if by_m.get("stockholders_equity") else None
    ann_rev = _annualized_flow(by_m.get("revenue", []))
    ann_gp = _annualized_flow(by_m.get("gross_profit", []))
    ann_ni = _annualized_flow(by_m.get("net_income", []))

    mkt_cap = (latest_close * shares) if (latest_close and shares and shares > 0) else None
    pe_ratio = (mkt_cap / ann_ni) if (mkt_cap and ann_ni and ann_ni > 0) else None
    pb_ratio = (mkt_cap / equity) if (mkt_cap and equity and equity > 0) else None
    roe = (ann_ni / equity) if (ann_ni is not None and equity and equity > 0) else None
    gross_margin = (ann_gp / ann_rev) if (ann_gp is not None and ann_rev and ann_rev > 0) else None
    net_margin = (ann_ni / ann_rev) if (ann_ni is not None and ann_rev and ann_rev > 0) else None

    rev_growth: float | None = None
    revs = by_m.get("revenue", [])
    if len(revs) >= 2:
        latest_r = revs[-1]
        ldays = (latest_r.period_end - latest_r.period_start).days if (latest_r.period_start and latest_r.period_end) else 365
        priors = [
            r
            for r in revs[:-1]
            if 320 <= (latest_r.period_end - r.period_end).days <= 410
            and (not (r.period_start and r.period_end) or abs((r.period_end - r.period_start).days - ldays) <= 35)
        ]
        if priors and abs(float(priors[-1].value)) > 0:
            rev_growth = (float(latest_r.value) - float(priors[-1].value)) / abs(float(priors[-1].value))

    return {
        "security_id": sec.security_id,
        "symbol": sec.canonical_symbol,
        "company_name": sec.company_name,
        "asset_type": sec.asset_type,
        "exchange_code": sec.exchange_code,
        "sector": sec.sector,
        "industry": sec.industry,
        "latest_date": latest_date,
        "price_source": source_name,
        "latest_close": round(latest_close, 4) if latest_close is not None else None,
        "dollar_volume": round(dollar_volume, 2) if dollar_volume is not None else None,
        "return_20d": round(ret_20d, 6) if ret_20d is not None else None,
        "return_60d": round(ret_60d, 6) if ret_60d is not None else None,
        "volatility_20d": round(vol_20d, 6) if vol_20d is not None else None,
        "market_cap": round(mkt_cap, 2) if mkt_cap is not None else None,
        "pe_ratio": round(pe_ratio, 4) if pe_ratio is not None else None,
        "pb_ratio": round(pb_ratio, 4) if pb_ratio is not None else None,
        "roe": round(roe, 6) if roe is not None else None,
        "revenue_growth_yoy": round(rev_growth, 6) if rev_growth is not None else None,
        "gross_margin": round(gross_margin, 6) if gross_margin is not None else None,
        "net_margin": round(net_margin, 6) if net_margin is not None else None,
    }


def _rule_matches(row: dict[str, Any], field: str, op: str, val: Any) -> bool:
    actual = row.get(field)
    if actual is None:
        return False
    if op == "gt":
        return float(actual) > float(val)
    if op == "gte":
        return float(actual) >= float(val)
    if op == "lt":
        return float(actual) < float(val)
    if op == "lte":
        return float(actual) <= float(val)
    if op == "eq":
        return str(actual).upper() == str(val).upper() if isinstance(actual, str) else float(actual) == float(val)
    if op == "neq":
        return str(actual).upper() != str(val).upper() if isinstance(actual, str) else float(actual) != float(val)
    if op == "between":
        return float(val[0]) <= float(actual) <= float(val[1])
    if op == "in":
        allowed = {str(x).upper() for x in (val if isinstance(val, list) else [val])}
        return str(actual).upper() in allowed
    return False


def execute_screener(
    db: Session,
    rules: list[dict[str, Any]],
    logic: str = "AND",
    universe_code: str = "US_CORE_50_STATIC",
    only_with_prices: bool = False,
    save_name: str | None = None,
) -> dict[str, Any]:
    logic_norm = logic.strip().upper()
    if logic_norm not in {"AND", "OR"}:
        logic_norm = "AND"

    for rule in rules:
        validate_screener_rule(
            field=str(rule.get("field") or ""),
            operator=str(rule.get("operator") or ""),
            value=rule.get("value"),
        )

    stmt = select(Security).where(Security.status == "ACTIVE")
    if universe_code == "US_CORE_50_STATIC":
        stmt = stmt.where(Security.asset_type == "COMMON_STOCK")
    securities = db.scalars(stmt.order_by(Security.canonical_symbol.asc())).all()

    matched: list[dict[str, Any]] = []
    for sec in securities:
        snap = compute_security_snapshot(db, sec)
        if only_with_prices and snap["latest_close"] is None:
            continue
        if not rules:
            matched.append(snap)
            continue
        evals = [
            _rule_matches(snap, str(r["field"]), str(r["operator"]), r["value"])
            for r in rules
        ]
        if (logic_norm == "AND" and all(evals)) or (logic_norm == "OR" and any(evals)):
            matched.append(snap)

    latest_ds = db.scalar(select(Dataset).order_by(desc(Dataset.created_at)).limit(1))
    saved_id: str | None = None
    if save_name:
        saved = SavedScreener(
            name=save_name,
            universe_code=universe_code,
            criteria_json={"logic": logic_norm, "rules": rules},
            last_match_count=len(matched),
            last_run_at=datetime.now(timezone.utc),
        )
        db.add(saved)
        db.commit()
        saved_id = saved.screener_id

    return {
        "screened_at": datetime.now(timezone.utc).isoformat(),
        "universe_code": universe_code,
        "is_pit_historical_universe": False,
        "universe_disclosure": "Current active constituents (static observation pool). Historical constituent membership differs from current constituents.",
        "dataset_version": latest_ds.version if latest_ds else "live-silver-cache",
        "logic": logic_norm,
        "rules_applied": rules,
        "match_count": len(matched),
        "saved_screener_id": saved_id,
        "results": matched,
    }
