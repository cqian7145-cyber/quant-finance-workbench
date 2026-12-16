from __future__ import annotations

from datetime import date, datetime, time as dtime, timezone
from typing import Any


def parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(val[:10])
    except ValueError:
        return None


def parse_acceptance_datetime(raw: str | None, fallback_filing_date: date | None) -> datetime | None:
    if raw:
        cleaned = raw.strip()
        try:
            if cleaned.endswith("Z"):
                return datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
            if "T" in cleaned:
                dt = datetime.fromisoformat(cleaned)
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            if len(cleaned) == 14 and cleaned.isdigit():
                return datetime(
                    int(cleaned[0:4]),
                    int(cleaned[4:6]),
                    int(cleaned[6:8]),
                    int(cleaned[8:10]),
                    int(cleaned[10:12]),
                    int(cleaned[12:14]),
                    tzinfo=timezone.utc,
                )
        except ValueError:
            pass
    if fallback_filing_date:
        # Conservative post-market-close UTC availability (17:30 ET / 21:30-22:30 UTC)
        return datetime.combine(fallback_filing_date, dtime(21, 30, 0), tzinfo=timezone.utc)
    return None


def extract_filings_from_submissions(
    submissions: dict[str, Any],
    cik10: str,
    allowed_forms: set[str] | None = None,
    limit: int = 80,
) -> list[dict[str, Any]]:
    forms_filter = allowed_forms or {"10-K", "10-Q", "8-K", "20-F", "10-K/A", "10-Q/A"}
    recent = ((submissions.get("filings") or {}).get("recent")) or {}
    accession_list = recent.get("accessionNumber") or []
    form_list = recent.get("form") or []
    filing_date_list = recent.get("filingDate") or []
    report_date_list = recent.get("reportDate") or []
    acceptance_list = recent.get("acceptanceDateTime") or []
    primary_doc_list = recent.get("primaryDocument") or []

    cik_int = int(cik10)
    results: list[dict[str, Any]] = []
    for idx, acc in enumerate(accession_list):
        form = form_list[idx] if idx < len(form_list) else ""
        if forms_filter and form not in forms_filter:
            continue
        f_date = parse_iso_date(filing_date_list[idx] if idx < len(filing_date_list) else None)
        r_date = parse_iso_date(report_date_list[idx] if idx < len(report_date_list) else None)
        acc_dt = parse_acceptance_datetime(
            acceptance_list[idx] if idx < len(acceptance_list) else None,
            f_date,
        )
        primary_doc = primary_doc_list[idx] if idx < len(primary_doc_list) else ""
        acc_nodash = str(acc).replace("-", "")
        if primary_doc:
            filing_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{primary_doc}"
        else:
            filing_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}"

        results.append(
            {
                "cik": cik10,
                "accession_no": str(acc),
                "form_type": form,
                "report_date": r_date,
                "filing_date": f_date,
                "accepted_at": acc_dt,
                "primary_document": primary_doc or None,
                "filing_url": filing_url,
            }
        )
        if len(results) >= limit:
            break
    return results
