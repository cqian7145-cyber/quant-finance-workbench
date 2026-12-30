from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Any
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from adapters.sec.companyfacts import compute_pit_ttm_flow, compute_pit_yoy_revenue_growth
from app.core.security import validate_screener_rule
from app.models.entities import CorporateAction, DailyBar, Dataset, FinancialFact, SavedScreener, Security


def _build_snapshot_from_preloaded(
    sec: Security,
    bars_desc: list[DailyBar],
    facts_asc: list[FinancialFact],
    splits_asc: list[tuple[date, float]],
) -> dict[str, Any]:
    latest_close: float | None = None
    unadj_latest_close: float | None = None
    latest_date: str | None = None
    source_name: str | None = None
    dollar_volume: float | None = None
    ret_20d: float | None = None
    ret_60d: float | None = None
    vol_20d: float | None = None

    if bars_desc:
        latest_bar = bars_desc[0]
        latest_close = float(latest_bar.close_raw or 0.0)
        fut_mult = 1.0
        for ex_dt, ratio in splits_asc:
            if ex_dt > latest_bar.trade_date:
                fut_mult *= ratio
        unadj_latest_close = latest_close * fut_mult
        latest_date = latest_bar.trade_date.isoformat()
        source_name = latest_bar.source_name
        recent_20 = bars_desc[:20]
        dollar_volume = float(
            sum(float(b.close_raw or 0.0) * int(b.volume or 0) for b in recent_20) / len(recent_20)
        )
        if len(bars_desc) > 20 and float(bars_desc[20].adjusted_close or 0) > 0:
            ret_20d = (float(bars_desc[0].adjusted_close) / float(bars_desc[20].adjusted_close)) - 1.0
        if len(bars_desc) > 60 and float(bars_desc[60].adjusted_close or 0) > 0:
            ret_60d = (float(bars_desc[0].adjusted_close) / float(bars_desc[60].adjusted_close)) - 1.0
        if len(bars_desc) >= 21:
            closes = [float(b.adjusted_close or b.close_raw or 0.0) for b in reversed(bars_desc[:21])]
            rets = [(closes[i] / closes[i - 1]) - 1.0 for i in range(1, len(closes)) if closes[i - 1] > 0]
            if len(rets) >= 5:
                mean_r = sum(rets) / len(rets)
                var_r = sum((r - mean_r) ** 2 for r in rets) / (len(rets) - 1)
                vol_20d = math.sqrt(var_r) * math.sqrt(252.0)

    by_m: dict[str, list[FinancialFact]] = {}
    for f in facts_asc:
        if f.canonical_metric:
            by_m.setdefault(f.canonical_metric, []).append(f)

    def _latest_instant(metric_name: str) -> tuple[float | None, date | None]:
        items = by_m.get(metric_name) or []
        if not items:
            return None, None
        return float(items[-1].value), items[-1].period_end

    shares_raw, shares_dt = _latest_instant("shares_outstanding")
    if shares_raw is None:
        shares_raw, shares_dt = _latest_instant("shares_diluted")
    shares_diluted_raw, diluted_dt = _latest_instant("shares_diluted")

    # Adjust historical SEC shares forward by any stock split that occurred AFTER the share-count period_end
    # so `latest_close * adjusted_shares` (and DCF per-share dilution) is 100% split-consistent!
    def _align_shares_to_latest(sh_val: float | None, sh_end: date | None) -> float | None:
        if sh_val is None or sh_val <= 0:
            return None
        if sh_end is None or not bars_desc:
            return sh_val
        latest_bar_dt = bars_desc[0].trade_date
        mult = 1.0
        for ex_dt, ratio in splits_asc:
            if sh_end < ex_dt <= latest_bar_dt:
                mult *= ratio
        return sh_val * mult

    shares = _align_shares_to_latest(shares_raw, shares_dt)
    shares_diluted = _align_shares_to_latest(shares_diluted_raw, diluted_dt) or shares
    equity, _ = _latest_instant("stockholders_equity")
    cash_eq, _ = _latest_instant("cash_and_equivalents")
    lt_debt, _ = _latest_instant("long_term_debt")

    ann_rev, rev_basis = compute_pit_ttm_flow(by_m.get("revenue", []))
    ann_gp, _ = compute_pit_ttm_flow(by_m.get("gross_profit", []))
    ann_ni, ni_basis = compute_pit_ttm_flow(by_m.get("net_income", []))
    ttm_ocf, ocf_basis = compute_pit_ttm_flow(by_m.get("operating_cash_flow", []))
    ttm_capex, _ = compute_pit_ttm_flow(by_m.get("capex", []))
    ttm_fcf = (ttm_ocf - abs(ttm_capex or 0.0)) if ttm_ocf is not None else None

    mkt_cap = (latest_close * shares) if (latest_close and shares and shares > 0) else None
    pe_ratio = (mkt_cap / ann_ni) if (mkt_cap and ann_ni and ann_ni > 0) else None
    pb_ratio = (mkt_cap / equity) if (mkt_cap and equity and equity > 0) else None
    roe = (ann_ni / equity) if (ann_ni is not None and equity and equity > 0) else None
    gross_margin = (ann_gp / ann_rev) if (ann_gp is not None and ann_rev and ann_rev > 0) else None
    net_margin = (ann_ni / ann_rev) if (ann_ni is not None and ann_rev and ann_rev > 0) else None
    rev_growth = compute_pit_yoy_revenue_growth(by_m.get("revenue", []))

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
        "unadjusted_close": round(unadj_latest_close, 4) if unadj_latest_close is not None else None,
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
        # Rich TTM & EV-to-Equity bridge fields for Company DCF Valuation Sandbox!
        "ttm_revenue": round(ann_rev, 2) if ann_rev is not None else None,
        "ttm_net_income": round(ann_ni, 2) if ann_ni is not None else None,
        "ttm_operating_cash_flow": round(ttm_ocf, 2) if ttm_ocf is not None else None,
        "ttm_capex": round(abs(ttm_capex), 2) if ttm_capex is not None else None,
        "ttm_free_cash_flow": round(ttm_fcf, 2) if ttm_fcf is not None else None,
        "ttm_flow_basis": ocf_basis if ttm_ocf is not None else (ni_basis or rev_basis),
        "cash_and_equivalents": round(cash_eq, 2) if cash_eq is not None else None,
        "total_debt": round(lt_debt, 2) if lt_debt is not None else None,
        "net_debt": round((lt_debt or 0.0) - (cash_eq or 0.0), 2) if (lt_debt is not None or cash_eq is not None) else None,
        "shares_diluted_aligned": round(shares_diluted, 2) if shares_diluted is not None else None,
    }


def compute_security_snapshot(db: Session, sec: Security) -> dict[str, Any]:
    bars = list(
        db.scalars(
            select(DailyBar)
            .where(DailyBar.security_id == sec.security_id)
            .order_by(desc(DailyBar.trade_date))
            .limit(65)
        ).all()
    )
    facts = list(
        db.scalars(
            select(FinancialFact)
            .where(
                FinancialFact.security_id == sec.security_id,
                FinancialFact.canonical_metric.in_(
                    [
                        "revenue",
                        "gross_profit",
                        "net_income",
                        "operating_cash_flow",
                        "capex",
                        "stockholders_equity",
                        "cash_and_equivalents",
                        "long_term_debt",
                        "shares_outstanding",
                        "shares_diluted",
                    ]
                ),
            )
            .order_by(FinancialFact.period_end.asc(), FinancialFact.available_at.asc())
        ).all()
    )
    splits = [
        (sp.ex_date, float(sp.ratio))
        for sp in db.scalars(
            select(CorporateAction)
            .where(
                CorporateAction.security_id == sec.security_id,
                CorporateAction.action_type == "SPLIT",
                CorporateAction.ex_date.is_not(None),
                CorporateAction.ratio.is_not(None),
            )
            .order_by(CorporateAction.ex_date.asc())
        ).all()
        if sp.ex_date and sp.ratio and float(sp.ratio) > 0
    ]
    return _build_snapshot_from_preloaded(sec, bars, facts, splits)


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
    """
    Executes whitelisted parameterized stock screen in 3 batched SQL queries (eliminating 2N+1 query storm!).
    """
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
    securities = list(db.scalars(stmt.order_by(Security.canonical_symbol.asc())).all())
    sec_ids = [s.security_id for s in securities]

    bars_by_sec: dict[str, list[DailyBar]] = {}
    facts_by_sec: dict[str, list[FinancialFact]] = {}
    splits_by_sec: dict[str, list[tuple[date, float]]] = {}

    if sec_ids:
        # Batch 1: recent bars (ordered descending per security, capped at 65 in memory)
        all_bars = db.scalars(
            select(DailyBar)
            .where(DailyBar.security_id.in_(sec_ids))
            .order_by(DailyBar.security_id.asc(), desc(DailyBar.trade_date))
        ).all()
        for b in all_bars:
            blist = bars_by_sec.setdefault(b.security_id, [])
            if len(blist) < 65:
                blist.append(b)

        # Batch 2: canonical financial facts
        all_facts = db.scalars(
            select(FinancialFact)
            .where(
                FinancialFact.security_id.in_(sec_ids),
                FinancialFact.canonical_metric.in_(
                    [
                        "revenue",
                        "gross_profit",
                        "net_income",
                        "operating_cash_flow",
                        "capex",
                        "stockholders_equity",
                        "cash_and_equivalents",
                        "long_term_debt",
                        "shares_outstanding",
                        "shares_diluted",
                    ]
                ),
            )
            .order_by(FinancialFact.period_end.asc(), FinancialFact.available_at.asc())
        ).all()
        for f in all_facts:
            facts_by_sec.setdefault(f.security_id, []).append(f)

        # Batch 3: stock split corporate actions
        all_splits = db.scalars(
            select(CorporateAction)
            .where(
                CorporateAction.security_id.in_(sec_ids),
                CorporateAction.action_type == "SPLIT",
                CorporateAction.ex_date.is_not(None),
                CorporateAction.ratio.is_not(None),
            )
            .order_by(CorporateAction.ex_date.asc())
        ).all()
        for sp in all_splits:
            if sp.ex_date and sp.ratio and float(sp.ratio) > 0:
                splits_by_sec.setdefault(sp.security_id, []).append((sp.ex_date, float(sp.ratio)))

    matched: list[dict[str, Any]] = []
    for sec in securities:
        snap = _build_snapshot_from_preloaded(
            sec,
            bars_by_sec.get(sec.security_id, []),
            facts_by_sec.get(sec.security_id, []),
            splits_by_sec.get(sec.security_id, []),
        )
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
