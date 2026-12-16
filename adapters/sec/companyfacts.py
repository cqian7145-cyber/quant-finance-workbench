from __future__ import annotations

import hashlib
from datetime import date, datetime, time as dtime, timezone
from decimal import Decimal
from typing import Any
from adapters.sec.submissions import parse_iso_date


# Ordered concept priority per canonical financial metric (strictly unit-checked)
CANONICAL_CONCEPT_MAP: list[tuple[str, str, str, str, set[str]]] = [
    # (taxonomy, concept, canonical_metric, statement_type, allowed_units)
    ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax", "revenue", "INCOME_STATEMENT", {"USD"}),
    ("us-gaap", "Revenues", "revenue", "INCOME_STATEMENT", {"USD"}),
    ("us-gaap", "SalesRevenueNet", "revenue", "INCOME_STATEMENT", {"USD"}),
    ("us-gaap", "GrossProfit", "gross_profit", "INCOME_STATEMENT", {"USD"}),
    ("us-gaap", "OperatingIncomeLoss", "operating_income", "INCOME_STATEMENT", {"USD"}),
    ("us-gaap", "NetIncomeLoss", "net_income", "INCOME_STATEMENT", {"USD"}),
    ("us-gaap", "EarningsPerShareDiluted", "eps_diluted", "INCOME_STATEMENT", {"USD/shares"}),
    ("us-gaap", "Assets", "total_assets", "BALANCE_SHEET", {"USD"}),
    ("us-gaap", "Liabilities", "total_liabilities", "BALANCE_SHEET", {"USD"}),
    ("us-gaap", "StockholdersEquity", "stockholders_equity", "BALANCE_SHEET", {"USD"}),
    ("us-gaap", "CashAndCashEquivalentsAtCarryingValue", "cash_and_equivalents", "BALANCE_SHEET", {"USD"}),
    ("us-gaap", "LongTermDebtNoncurrent", "long_term_debt", "BALANCE_SHEET", {"USD"}),
    ("us-gaap", "LongTermDebt", "long_term_debt", "BALANCE_SHEET", {"USD"}),
    ("us-gaap", "NetCashProvidedByUsedInOperatingActivities", "operating_cash_flow", "CASH_FLOW", {"USD"}),
    ("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment", "capex", "CASH_FLOW", {"USD"}),
    ("dei", "EntityCommonStockSharesOutstanding", "shares_outstanding", "SHARES", {"shares"}),
    ("us-gaap", "CommonStockSharesOutstanding", "shares_outstanding", "SHARES", {"shares"}),
    ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding", "shares_diluted", "SHARES", {"shares"}),
]


def extract_financial_facts(
    company_facts: dict[str, Any],
    source_url: str,
    filing_acceptance_by_accession: dict[str, datetime] | None = None,
    min_year: int = 2018,
) -> list[dict[str, Any]]:
    """
    Extracts standardized XBRL facts while strictly separating `period_end` from `available_at`.
    Historical PIT queries MUST filter on `available_at <= decision_timestamp`.
    """
    acceptance_lookup = filing_acceptance_by_accession or {}
    facts_root = company_facts.get("facts") or {}
    extracted: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str, str, str]] = set()

    for taxonomy, concept, canonical_metric, statement_type, allowed_units in CANONICAL_CONCEPT_MAP:
        tax_obj = facts_root.get(taxonomy) or {}
        concept_obj = tax_obj.get(concept)
        if not concept_obj:
            continue
        units_map = concept_obj.get("units") or {}
        for unit_name, entries in units_map.items():
            if unit_name not in allowed_units:
                continue
            for item in entries:
                val = item.get("val")
                end_dt = parse_iso_date(item.get("end"))
                filed_dt = parse_iso_date(item.get("filed"))
                if val is None or end_dt is None:
                    continue
                if end_dt.year < min_year:
                    continue
                start_dt = parse_iso_date(item.get("start"))
                acc_no = str(item.get("accn") or "")
                fy = item.get("fy")
                fp = item.get("fp")
                frame = item.get("frame")
                form = str(item.get("form") or "")
                if form and form not in {"10-K", "10-Q", "20-F", "10-K/A", "10-Q/A", "8-K"}:
                    continue

                dedup_key = (taxonomy, concept, unit_name, end_dt.isoformat(), acc_no)
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)

                # Determine exact PIT availability timestamp:
                # 1) Exact SEC EDGAR acceptanceDateTime from Submissions when matched by accession_no
                # 2) Otherwise conservative post-close UTC timestamp on `filed` date (22:00 UTC)
                # NEVER use `period_end` as `available_at`!
                if acc_no and acc_no in acceptance_lookup:
                    accepted_ts = acceptance_lookup[acc_no]
                    filed_ts = accepted_ts
                    available_ts = accepted_ts
                elif filed_dt is not None:
                    filed_ts = datetime.combine(filed_dt, dtime(22, 0, 0), tzinfo=timezone.utc)
                    available_ts = filed_ts
                else:
                    # Skip malformed facts lacking any filing/disclosure timestamp
                    continue

                # Ensure available_at is strictly never earlier than period_end
                period_floor = datetime.combine(end_dt, dtime(23, 59, 59), tzinfo=timezone.utc)
                if available_ts < period_floor:
                    available_ts = period_floor

                raw_sig = f"{taxonomy}:{concept}:{unit_name}:{end_dt}:{acc_no}:{val}"
                content_hash = hashlib.sha256(raw_sig.encode("utf-8")).hexdigest()

                extracted.append(
                    {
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
                        "frame": str(frame) if frame else None,
                        "filed_at": filed_ts,
                        "available_at": available_ts,
                        "accession_no": acc_no or None,
                        "dimensions": {"form": form} if form else {},
                        "source_url": source_url,
                        "content_hash": content_hash,
                    }
                )

    return extracted
