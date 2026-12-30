from __future__ import annotations

import hashlib
from datetime import date, datetime, time as dtime, timezone
from decimal import Decimal
from typing import Any
from adapters.sec.submissions import parse_iso_date


# Ordered concept priority per canonical financial metric (strictly unit-checked, lower priority_rank wins)
CANONICAL_CONCEPT_MAP: list[tuple[str, str, str, str, set[str], int]] = [
    # (taxonomy, concept, canonical_metric, statement_type, allowed_units, priority_rank)
    ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax", "revenue", "INCOME_STATEMENT", {"USD"}, 1),
    ("us-gaap", "Revenues", "revenue", "INCOME_STATEMENT", {"USD"}, 2),
    ("us-gaap", "SalesRevenueNet", "revenue", "INCOME_STATEMENT", {"USD"}, 3),
    ("us-gaap", "GrossProfit", "gross_profit", "INCOME_STATEMENT", {"USD"}, 1),
    ("us-gaap", "OperatingIncomeLoss", "operating_income", "INCOME_STATEMENT", {"USD"}, 1),
    ("us-gaap", "NetIncomeLoss", "net_income", "INCOME_STATEMENT", {"USD"}, 1),
    ("us-gaap", "EarningsPerShareDiluted", "eps_diluted", "INCOME_STATEMENT", {"USD/shares"}, 1),
    ("us-gaap", "Assets", "total_assets", "BALANCE_SHEET", {"USD"}, 1),
    ("us-gaap", "Liabilities", "total_liabilities", "BALANCE_SHEET", {"USD"}, 1),
    ("us-gaap", "StockholdersEquity", "stockholders_equity", "BALANCE_SHEET", {"USD"}, 1),
    ("us-gaap", "CashAndCashEquivalentsAtCarryingValue", "cash_and_equivalents", "BALANCE_SHEET", {"USD"}, 1),
    ("us-gaap", "LongTermDebtNoncurrent", "long_term_debt", "BALANCE_SHEET", {"USD"}, 1),
    ("us-gaap", "LongTermDebt", "long_term_debt", "BALANCE_SHEET", {"USD"}, 2),
    ("us-gaap", "NetCashProvidedByUsedInOperatingActivities", "operating_cash_flow", "CASH_FLOW", {"USD"}, 1),
    ("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment", "capex", "CASH_FLOW", {"USD"}, 1),
    ("dei", "EntityCommonStockSharesOutstanding", "shares_outstanding", "SHARES", {"shares"}, 1),
    ("us-gaap", "CommonStockSharesOutstanding", "shares_outstanding", "SHARES", {"shares"}, 2),
    ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding", "shares_diluted", "SHARES", {"shares"}, 1),
]

FLOW_STATEMENT_TYPES = {"INCOME_STATEMENT", "CASH_FLOW"}


def classify_period_kind(statement_type: str, start_dt: date | None, end_dt: date) -> tuple[str, int]:
    """
    Strictly classifies XBRL reporting interval so 3M single-quarter facts are NEVER mixed
    with 6M/9M YTD cumulative or 12M annual facts!
    """
    if statement_type not in FLOW_STATEMENT_TYPES or start_dt is None:
        return "INSTANT", 0
    days = (end_dt - start_dt).days
    if 70 <= days <= 112:
        return "Q_SINGLE", days
    if 165 <= days <= 205:
        return "YTD_6M", days
    if 255 <= days <= 295:
        return "YTD_9M", days
    if 345 <= days <= 385:
        return "FY_12M", days
    return "OTHER_DURATION", days


def extract_financial_facts(
    company_facts: dict[str, Any],
    source_url: str,
    filing_acceptance_by_accession: dict[str, datetime] | None = None,
    min_year: int = 2018,
) -> list[dict[str, Any]]:
    """
    Extracts standardized consolidated XBRL facts while:
    1) Filtering out dimensional/segment breakdown items (`segment` in item) so consolidated totals aren't overwritten.
    2) Including `period_start` + `period_kind` (`Q_SINGLE`, `YTD_6M`, `YTD_9M`, `FY_12M`, `INSTANT`) in deduplication.
    3) Deduplicating across synonymous US-GAAP tags per `(canonical_metric, period_kind, period_end, accession_no)` by tag priority.
    4) Strictly separating `period_end` from SEC public disclosure `available_at`.
    """
    acceptance_lookup = filing_acceptance_by_accession or {}
    facts_root = company_facts.get("facts") or {}

    # Keyed by (canonical_metric, unit_name, period_kind, period_end_iso, acc_no) -> (priority_rank, fact_dict)
    best_by_canonical_slot: dict[tuple[str, str, str, str, str], tuple[int, dict[str, Any]]] = {}

    for taxonomy, concept, canonical_metric, statement_type, allowed_units, priority_rank in CANONICAL_CONCEPT_MAP:
        tax_obj = facts_root.get(taxonomy) or {}
        concept_obj = tax_obj.get(concept)
        if not concept_obj:
            continue
        units_map = concept_obj.get("units") or {}
        for unit_name, entries in units_map.items():
            if unit_name not in allowed_units:
                continue
            for item in entries:
                # Reject segment/axis sub-breakdowns if present in XBRL fact payload
                if item.get("segment") is not None:
                    continue

                val = item.get("val")
                end_dt = parse_iso_date(item.get("end"))
                filed_dt = parse_iso_date(item.get("filed"))
                if val is None or end_dt is None:
                    continue
                if end_dt.year < min_year:
                    continue

                start_dt = parse_iso_date(item.get("start"))
                if statement_type in FLOW_STATEMENT_TYPES and start_dt is None:
                    # Flow metrics without a duration start date are malformed
                    continue

                period_kind, duration_days = classify_period_kind(statement_type, start_dt, end_dt)
                if period_kind == "OTHER_DURATION":
                    continue

                acc_no = str(item.get("accn") or "")
                fy = item.get("fy")
                fp = item.get("fp")
                frame = str(item.get("frame") or "")
                # SEC XBRL frames with trailing 'I' or extra axis suffix beyond CY2024Q1 indicate dimensional breakdowns
                if frame and len(frame) > 10:
                    continue

                form = str(item.get("form") or "")
                if form and form not in {"10-K", "10-Q", "20-F", "10-K/A", "10-Q/A", "8-K"}:
                    continue

                if acc_no and acc_no in acceptance_lookup:
                    accepted_ts = acceptance_lookup[acc_no]
                    filed_ts = accepted_ts
                    available_ts = accepted_ts
                elif filed_dt is not None:
                    filed_ts = datetime.combine(filed_dt, dtime(22, 0, 0), tzinfo=timezone.utc)
                    available_ts = filed_ts
                else:
                    continue

                period_floor = datetime.combine(end_dt, dtime(23, 59, 59), tzinfo=timezone.utc)
                if available_ts < period_floor:
                    available_ts = period_floor

                slot_key = (canonical_metric, unit_name, period_kind, end_dt.isoformat(), acc_no)
                existing = best_by_canonical_slot.get(slot_key)
                if existing is not None and existing[0] <= priority_rank:
                    continue

                raw_sig = f"{taxonomy}:{concept}:{unit_name}:{start_dt}:{end_dt}:{period_kind}:{acc_no}:{val}"
                content_hash = hashlib.sha256(raw_sig.encode("utf-8")).hexdigest()

                dims: dict[str, Any] = {"period_kind": period_kind, "duration_days": duration_days}
                if form:
                    dims["form"] = form

                fact_record = {
                    "taxonomy": taxonomy,
                    "concept": concept,
                    "canonical_metric": canonical_metric,
                    "statement_type": statement_type,
                    "unit": unit_name,
                    "value": Decimal(str(val)),
                    "period_start": start_dt,
                    "period_end": end_dt,
                    "fiscal_year": int(fy) if isinstance(fy, int) else None,
                    "fiscal_period": str(fp) if fp else None,
                    "frame": frame or None,
                    "filed_at": filed_ts,
                    "available_at": available_ts,
                    "accession_no": acc_no or None,
                    "dimensions": dims,
                    "source_url": source_url,
                    "content_hash": content_hash,
                }
                best_by_canonical_slot[slot_key] = (priority_rank, fact_record)

    extracted = [pair[1] for pair in best_by_canonical_slot.values()]
    extracted.sort(key=lambda r: (r["period_end"], r["available_at"], r["canonical_metric"]))
    return extracted


def compute_pit_ttm_flow(facts: list[Any], decision_ts: datetime | None = None) -> tuple[float | None, str]:
    """
    Computes exact Point-in-Time Trailing-Twelve-Month (TTM) value for a flow metric
    (`revenue`, `net_income`, `gross_profit`, `operating_income`, `operating_cash_flow`, `capex`)
    from visible SEC facts without mixing YTD cumulative figures with single quarters:
    1) Filters strictly to `available_at <= decision_ts` when `decision_ts` is provided.
    2) Deduplicates restatements per `(period_kind, period_end)` by taking the latest `available_at <= decision_ts`.
    3) Reconstructs missing single quarters from YTD (`Q2 = YTD_6M - Q1`, `Q3 = YTD_9M - YTD_6M`, `Q4 = FY_12M - YTD_9M` or `FY_12M - (Q1+Q2+Q3)`).
    4) Prefers summing 4 consecutive non-overlapping single quarters (~365d total span) when newer than the latest `FY_12M`,
       or returns the latest `FY_12M` annual filing when it is the freshest period!
    """
    visible: list[Any] = []
    for f in facts:
        avail = f.available_at if hasattr(f, "available_at") else f["available_at"]
        if avail.tzinfo is None:
            avail = avail.replace(tzinfo=timezone.utc)
        if decision_ts is not None and avail > decision_ts:
            continue
        visible.append(f)

    if not visible:
        return None, "NONE"

    def _get(obj: Any, attr: str) -> Any:
        return getattr(obj, attr) if hasattr(obj, attr) else obj.get(attr)

    by_kind_end: dict[tuple[str, date], tuple[datetime, float, date | None]] = {}
    for f in visible:
        p_start: date | None = _get(f, "period_start")
        p_end: date = _get(f, "period_end")
        dims = _get(f, "dimensions") or {}
        p_kind = dims.get("period_kind")
        if not p_kind:
            st_type = _get(f, "statement_type") or "INCOME_STATEMENT"
            p_kind, _ = classify_period_kind(st_type, p_start, p_end)
        avail = _get(f, "available_at")
        if avail.tzinfo is None:
            avail = avail.replace(tzinfo=timezone.utc)
        val = float(_get(f, "value"))
        key = (p_kind, p_end)
        prev = by_kind_end.get(key)
        if prev is None or avail >= prev[0]:
            by_kind_end[key] = (avail, val, p_start)

    quarters: dict[date, float] = {
        end_d: tup[1] for (kind, end_d), tup in by_kind_end.items() if kind == "Q_SINGLE"
    }
    ytd6: dict[date, tuple[float, date | None]] = {
        end_d: (tup[1], tup[2]) for (kind, end_d), tup in by_kind_end.items() if kind == "YTD_6M"
    }
    ytd9: dict[date, tuple[float, date | None]] = {
        end_d: (tup[1], tup[2]) for (kind, end_d), tup in by_kind_end.items() if kind == "YTD_9M"
    }
    fy12: dict[date, tuple[float, date | None]] = {
        end_d: (tup[1], tup[2]) for (kind, end_d), tup in by_kind_end.items() if kind == "FY_12M"
    }

    # Derive Q2 from YTD_6M - Q1 when Q2 single quarter wasn't separately tagged
    for end6, (val6, start6) in ytd6.items():
        if end6 not in quarters and start6 is not None:
            q1_cands = [v for d, v in quarters.items() if start6 < d < end6 and 70 <= (d - start6).days <= 112]
            if len(q1_cands) == 1:
                quarters[end6] = val6 - q1_cands[0]

    # Derive Q3 from YTD_9M - YTD_6M
    for end9, (val9, start9) in ytd9.items():
        if end9 not in quarters and start9 is not None:
            y6_cands = [v for d, (v, s6) in ytd6.items() if s6 == start9 and 70 <= (end9 - d).days <= 112]
            if len(y6_cands) == 1:
                quarters[end9] = val9 - y6_cands[0]

    # Derive Q4 from FY_12M - YTD_9M or FY_12M - (Q1 + Q2 + Q3)
    for end12, (val12, start12) in fy12.items():
        if end12 not in quarters and start12 is not None:
            y9_cands = [v for d, (v, s9) in ytd9.items() if s9 == start12 and 70 <= (end12 - d).days <= 115]
            if len(y9_cands) == 1:
                quarters[end12] = val12 - y9_cands[0]
            else:
                prior_3q = [
                    v for d, v in sorted(quarters.items()) if start12 < d < end12
                ]
                if len(prior_3q) == 3:
                    quarters[end12] = val12 - sum(prior_3q)

    latest_fy_end = max(fy12.keys()) if fy12 else None
    sorted_q_dates = sorted(quarters.keys())
    latest_q_end = sorted_q_dates[-1] if sorted_q_dates else None

    # Check if we have 4 consecutive quarters ending at latest_q_end (~250..310 days between Q_{t-3} end and Q_t end)
    if len(sorted_q_dates) >= 4:
        last4_dates = sorted_q_dates[-4:]
        span_days = (last4_dates[-1] - last4_dates[0]).days
        if 245 <= span_days <= 315:
            if latest_fy_end is None or last4_dates[-1] >= latest_fy_end:
                return sum(quarters[d] for d in last4_dates), "TTM_4Q"

    if latest_fy_end is not None and (latest_q_end is None or latest_fy_end >= latest_q_end):
        return fy12[latest_fy_end][0], "FY_12M"

    # Fallback when fewer than 4 quarters exist in DB (e.g., unit test or newly listed issuer)
    if latest_q_end is not None:
        return quarters[latest_q_end] * 4.0, "ANNUALIZED_SINGLE_Q"
    if ytd9:
        latest_y9 = max(ytd9.keys())
        return ytd9[latest_y9][0] * (4.0 / 3.0), "ANNUALIZED_YTD_9M"
    if ytd6:
        latest_y6 = max(ytd6.keys())
        return ytd6[latest_y6][0] * 2.0, "ANNUALIZED_YTD_6M"
    if latest_fy_end is not None:
        return fy12[latest_fy_end][0], "FY_12M"

    return None, "NONE"


def compute_pit_yoy_revenue_growth(facts: list[Any], decision_ts: datetime | None = None) -> float | None:
    """Computes clean same-period-kind (`Q_SINGLE` vs `Q_SINGLE` or `FY_12M` vs `FY_12M`) YoY revenue growth."""
    visible: list[Any] = []
    for f in facts:
        avail = f.available_at if hasattr(f, "available_at") else f["available_at"]
        if avail.tzinfo is None:
            avail = avail.replace(tzinfo=timezone.utc)
        if decision_ts is not None and avail > decision_ts:
            continue
        visible.append(f)

    if len(visible) < 2:
        return None

    def _get(obj: Any, attr: str) -> Any:
        return getattr(obj, attr) if hasattr(obj, attr) else obj.get(attr)

    by_kind: dict[str, dict[date, tuple[datetime, float]]] = {}
    for f in visible:
        p_start: date | None = _get(f, "period_start")
        p_end: date = _get(f, "period_end")
        dims = _get(f, "dimensions") or {}
        p_kind = dims.get("period_kind") or classify_period_kind("INCOME_STATEMENT", p_start, p_end)[0]
        if p_kind not in {"Q_SINGLE", "FY_12M"}:
            continue
        avail = _get(f, "available_at")
        if avail.tzinfo is None:
            avail = avail.replace(tzinfo=timezone.utc)
        slot = by_kind.setdefault(p_kind, {})
        if p_end not in slot or avail >= slot[p_end][0]:
            slot[p_end] = (avail, float(_get(f, "value")))

    # Prefer comparing latest Q_SINGLE YoY, otherwise latest FY_12M YoY
    for kind in ("Q_SINGLE", "FY_12M"):
        series = sorted((d, tup[1]) for d, tup in by_kind.get(kind, {}).items())
        if len(series) >= 2:
            latest_d, latest_v = series[-1]
            priors = [v for d, v in series[:-1] if 330 <= (latest_d - d).days <= 400]
            if priors and abs(priors[-1]) > 0:
                return (latest_v - priors[-1]) / abs(priors[-1])

    return None
