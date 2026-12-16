from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
import duckdb
import pandas as pd
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session

from adapters.fred.client import FredClient
from adapters.market_data.yahoo_chart_client import YahooChartDailyAdapter
from adapters.openbb.client import OpenBBClient
from adapters.openbb.version_probe import probe_openbb_environment
from adapters.sec.client import SecEdgarClient
from adapters.sec.companyfacts import extract_financial_facts
from adapters.sec.submissions import extract_filings_from_submissions
from app.core.config import Settings, get_settings
from app.core.errors import AquilaError
from app.models.entities import (
    CorporateAction,
    DailyBar,
    DataSourceRecord,
    Dataset,
    Filing,
    FinancialFact,
    IngestionRun,
    MacroObservation,
    QualityCheck,
    Security,
    SymbolHistory,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def resolve_security(db: Session, identifier: str, as_of_date: date | None = None) -> Security:
    clean = identifier.strip()
    by_id = db.get(Security, clean)
    if by_id is not None:
        return by_id

    upper = clean.upper()
    by_sym = db.scalar(select(Security).where(Security.canonical_symbol == upper))
    if by_sym is not None:
        return by_sym

    # Check historical symbol changes (e.g., FB -> META)
    stmt = select(SymbolHistory).where(SymbolHistory.symbol == upper)
    if as_of_date is not None:
        stmt = stmt.where(
            SymbolHistory.valid_from <= as_of_date,
            or_(SymbolHistory.valid_to.is_(None), SymbolHistory.valid_to >= as_of_date),
        )
    hist = db.scalar(stmt)
    if hist is not None:
        sec = db.get(Security, hist.security_id)
        if sec is not None:
            return sec

    raise AquilaError(
        code="SECURITY_NOT_FOUND",
        message=f"Security '{identifier}' is not registered in reference.securities.",
        status_code=404,
    )


def validate_daily_bars_quality(bars: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    valid_rows: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []

    ohlc_failures = 0
    pos_failures = 0
    dup_failures = 0
    seen_dates: set[tuple[str, date]] = set()
    sources = {b.get("source_name", "unknown") for b in bars}

    for b in bars:
        key = (str(b["symbol"]), b["trade_date"])
        if key in seen_dates:
            dup_failures += 1
            continue
        seen_dates.add(key)

        o = Decimal(str(b["open_raw"]))
        h = Decimal(str(b["high_raw"]))
        low = Decimal(str(b["low_raw"]))
        c = Decimal(str(b["close_raw"]))
        vol = int(b.get("volume") or 0)

        if o <= 0 or h <= 0 or low <= 0 or c <= 0 or vol < 0:
            pos_failures += 1
            continue
        if h < max(o, c, low) or low > min(o, c, h):
            ohlc_failures += 1
            continue

        valid_rows.append(b)

    total = len(bars)
    checks.append(
        {
            "check_name": "BAR_OHLC_BOUNDS_CHECK",
            "severity": "ERROR",
            "status": "PASSED" if ohlc_failures == 0 else "WARNING",
            "checked_rows": total,
            "failed_rows": ohlc_failures,
            "details_json": {"rule": "high >= max(open, close, low) and low <= min(open, close, high)"},
        }
    )
    checks.append(
        {
            "check_name": "BAR_POSITIVE_PRICE_VOLUME_CHECK",
            "severity": "ERROR",
            "status": "PASSED" if pos_failures == 0 else "WARNING",
            "checked_rows": total,
            "failed_rows": pos_failures,
            "details_json": {"rule": "prices > 0 and volume >= 0"},
        }
    )
    checks.append(
        {
            "check_name": "BAR_UNIQUENESS_AND_SOURCE_CHECK",
            "severity": "ERROR",
            "status": "PASSED" if (dup_failures == 0 and len(sources) <= 1) else "FAILED",
            "checked_rows": total,
            "failed_rows": dup_failures,
            "details_json": {"sources": sorted(sources), "duplicate_rows": dup_failures},
        }
    )
    return valid_rows, checks


def ingest_sec_for_symbol(
    db: Session,
    symbol: str,
    settings: Settings | None = None,
    job_id: str | None = None,
    min_year: int = 2019,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    sec = resolve_security(db, symbol)
    if not sec.cik:
        raise AquilaError(
            code="MISSING_SEC_CIK",
            message=f"Security '{sec.canonical_symbol}' has no SEC CIK (e.g., non-CIK asset).",
            status_code=400,
        )

    run = IngestionRun(
        job_id=job_id,
        source_code="sec_edgar",
        scope="SEC_SUBMISSIONS_AND_XBRL",
        symbols_json=[sec.canonical_symbol],
        status="RUNNING",
    )
    db.add(run)
    db.commit()

    client = SecEdgarClient(
        user_agent=cfg.sec_user_agent,
        bronze_dir=cfg.resolved_data_root / "bronze" / "sec",
    )
    try:
        sub_json, sub_bronze, _, _ = client.get_submissions(sec.cik)
        filings_data = extract_filings_from_submissions(sub_json, SecEdgarClient.normalize_cik(sec.cik))

        acceptance_map: dict[str, datetime] = {}
        existing_accessions = {
            row.accession_no: row
            for row in db.scalars(select(Filing).where(Filing.security_id == sec.security_id)).all()
        }
        filings_added = 0
        for f_item in filings_data:
            if f_item["accepted_at"]:
                acceptance_map[f_item["accession_no"]] = f_item["accepted_at"]
            if f_item["accession_no"] in existing_accessions:
                filing_obj = existing_accessions[f_item["accession_no"]]
                filing_obj.accepted_at = f_item["accepted_at"]
            else:
                filing_obj = Filing(security_id=sec.security_id, **f_item)
                db.add(filing_obj)
                existing_accessions[f_item["accession_no"]] = filing_obj
                filings_added += 1
        db.flush()

        filing_id_by_acc = {acc: obj.filing_id for acc, obj in existing_accessions.items()}

        # ETFs often do not publish US-GAAP operating company facts; handle gracefully
        facts_added = 0
        pit_violations = 0
        silver_path: Path | None = None
        try:
            facts_json, _, _, facts_url = client.get_company_facts(sec.cik)
            extracted_facts = extract_financial_facts(
                facts_json,
                source_url=facts_url,
                filing_acceptance_by_accession=acceptance_map,
                min_year=min_year,
            )
        except Exception:
            extracted_facts = []

        if extracted_facts:
            db.execute(delete(FinancialFact).where(FinancialFact.security_id == sec.security_id))
            silver_records: list[dict[str, Any]] = []
            for fact in extracted_facts:
                end_dt: date = fact["period_end"]
                avail_dt: datetime = fact["available_at"]
                if avail_dt.date() < end_dt:
                    pit_violations += 1
                    continue
                acc_no = fact.get("accession_no")
                db.add(
                    FinancialFact(
                        security_id=sec.security_id,
                        filing_id=filing_id_by_acc.get(acc_no) if acc_no else None,
                        **fact,
                    )
                )
                facts_added += 1
                silver_records.append(
                    {
                        "security_id": sec.security_id,
                        "symbol": sec.canonical_symbol,
                        "taxonomy": fact["taxonomy"],
                        "concept": fact["concept"],
                        "canonical_metric": fact["canonical_metric"],
                        "statement_type": fact["statement_type"],
                        "unit": fact["unit"],
                        "value": float(fact["value"]),
                        "period_start": fact["period_start"],
                        "period_end": fact["period_end"],
                        "fiscal_year": fact["fiscal_year"],
                        "fiscal_period": fact["fiscal_period"],
                        "filed_at": fact["filed_at"],
                        "available_at": fact["available_at"],
                        "accession_no": fact["accession_no"],
                        "source_url": fact["source_url"],
                    }
                )

            if silver_records:
                silver_path = cfg.resolved_data_root / "silver" / "fundamentals" / f"{sec.canonical_symbol}_facts.parquet"
                pd.DataFrame(silver_records).to_parquet(silver_path, index=False)

        db.add(
            QualityCheck(
                ingestion_id=run.ingestion_id,
                check_name="SEC_PIT_AVAILABLE_AFTER_PERIOD_END",
                severity="ERROR",
                status="PASSED" if pit_violations == 0 else "FAILED",
                checked_rows=facts_added + pit_violations,
                failed_rows=pit_violations,
                details_json={"symbol": sec.canonical_symbol, "filings_ingested": len(filings_data)},
            )
        )

        src = db.scalar(select(DataSourceRecord).where(DataSourceRecord.code == "sec_edgar"))
        if src:
            src.status = "HEALTHY"
            src.last_checked_at = utcnow()
            src.last_success_at = utcnow()

        run.status = "SUCCEEDED"
        run.rows_written = filings_added + facts_added
        run.bronze_uri = str(sub_bronze)
        run.silver_uri = str(silver_path) if silver_path else None
        run.finished_at = utcnow()
        db.commit()
        return {
            "symbol": sec.canonical_symbol,
            "security_id": sec.security_id,
            "filings_total": len(filings_data),
            "filings_added": filings_added,
            "facts_written": facts_added,
            "silver_uri": str(silver_path) if silver_path else None,
        }
    except Exception as exc:
        run.status = "FAILED"
        run.error_summary = str(exc)
        run.finished_at = utcnow()
        db.commit()
        raise


def ingest_fred_macro(
    db: Session,
    series_ids: list[str] | None = None,
    vintage_date: date | None = None,
    settings: Settings | None = None,
    job_id: str | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    targets = series_ids or ["DFF", "DGS10", "DGS2", "UNRATE", "CPIAUCSL", "VIXCLS"]

    run = IngestionRun(
        job_id=job_id,
        source_code="fred_alfred",
        scope="MACRO_SERIES",
        symbols_json=targets,
        status="RUNNING",
    )
    db.add(run)
    db.commit()

    client = FredClient(
        bronze_dir=cfg.resolved_data_root / "bronze" / "fred",
        api_key=cfg.fred_api_key,
    )
    total_written = 0
    all_rows_for_parquet: list[dict[str, Any]] = []
    last_bronze: Path | None = None

    try:
        for sid in targets:
            rows, bronze_path, _ = client.fetch_series(sid, vintage_date=vintage_date)
            last_bronze = bronze_path
            existing_keys = {
                (r.observation_date, r.vintage_date)
                for r in db.scalars(select(MacroObservation).where(MacroObservation.series_id == sid)).all()
            }
            for item in rows:
                key = (item["observation_date"], item["vintage_date"])
                if key not in existing_keys:
                    db.add(MacroObservation(**item))
                    existing_keys.add(key)
                    total_written += 1
                all_rows_for_parquet.append(
                    {
                        **item,
                        "value": float(item["value"]) if item["value"] is not None else None,
                    }
                )

        silver_path = cfg.resolved_data_root / "silver" / "macro" / "macro_observations.parquet"
        if all_rows_for_parquet:
            pd.DataFrame(all_rows_for_parquet).to_parquet(silver_path, index=False)

        db.add(
            QualityCheck(
                ingestion_id=run.ingestion_id,
                check_name="MACRO_VINTAGE_COMPLETENESS_CHECK",
                severity="ERROR",
                status="PASSED" if len(all_rows_for_parquet) > 0 else "FAILED",
                checked_rows=len(all_rows_for_parquet),
                failed_rows=0,
                details_json={"series": targets, "api_key_mode": bool(cfg.fred_api_key)},
            )
        )

        src = db.scalar(select(DataSourceRecord).where(DataSourceRecord.code == "fred_alfred"))
        if src:
            src.status = "HEALTHY"
            src.last_checked_at = utcnow()
            src.last_success_at = utcnow()

        run.status = "SUCCEEDED"
        run.rows_written = total_written
        run.bronze_uri = str(last_bronze) if last_bronze else None
        run.silver_uri = str(silver_path)
        run.finished_at = utcnow()
        db.commit()
        return {
            "series_ingested": targets,
            "rows_written": total_written,
            "total_observations_cached": len(all_rows_for_parquet),
            "silver_uri": str(silver_path),
        }
    except Exception as exc:
        run.status = "FAILED"
        run.error_summary = str(exc)
        run.finished_at = utcnow()
        db.commit()
        raise


def ingest_market_bars(
    db: Session,
    symbols: list[str],
    start_date: date = date(2021, 1, 1),
    end_date: date | None = None,
    settings: Settings | None = None,
    job_id: str | None = None,
) -> dict[str, Any]:
    cfg = settings or get_settings()
    clean_symbols = [s.strip().upper() for s in symbols if s.strip()]
    run = IngestionRun(
        job_id=job_id,
        source_code="yahoo_chart_eod",
        scope="DAILY_BARS_AND_CORPORATE_ACTIONS",
        symbols_json=clean_symbols,
        status="RUNNING",
    )
    db.add(run)
    db.commit()

    obb_probe = probe_openbb_environment(cfg.openbb_base_url, cfg.openbb_python_exe)
    obb_client = OpenBBClient(cfg.openbb_base_url) if obb_probe.get("rest_online") else None
    yahoo = YahooChartDailyAdapter(bronze_dir=cfg.resolved_data_root / "bronze" / "market")

    total_written = 0
    actions_written = 0
    per_symbol_counts: dict[str, int] = {}
    last_bronze: Path | None = None
    last_silver: Path | None = None

    try:
        for sym in clean_symbols:
            sec = resolve_security(db, sym)
            bars: list[dict[str, Any]] = []
            corp_actions: list[dict[str, Any]] = []
            if obb_client is not None:
                try:
                    bars = obb_client.fetch_daily_bars(sec.canonical_symbol, start_date=start_date)
                except Exception:
                    bars = []
            if not bars:
                bars, corp_actions, bronze_path, _ = yahoo.fetch_daily_bars_and_actions(
                    sec.canonical_symbol, start_date=start_date, end_date=end_date
                )
                last_bronze = bronze_path

            valid_bars, qc_items = validate_daily_bars_quality(bars)
            for qc in qc_items:
                db.add(QualityCheck(ingestion_id=run.ingestion_id, **qc))

            if not valid_bars:
                raise AquilaError(
                    code="EMPTY_VALID_BARS",
                    message=f"No valid daily bars passed quality gates for {sec.canonical_symbol}.",
                    status_code=502,
                )

            src_name = valid_bars[0]["source_name"]
            adj_method = valid_bars[0]["adjustment_method"]
            db.execute(
                delete(DailyBar).where(
                    and_(
                        DailyBar.security_id == sec.security_id,
                        DailyBar.source_name == src_name,
                        DailyBar.adjustment_method == adj_method,
                        DailyBar.trade_date >= start_date,
                    )
                )
            )
            for b in valid_bars:
                db.add(DailyBar(security_id=sec.security_id, **b))
            total_written += len(valid_bars)
            per_symbol_counts[sec.canonical_symbol] = len(valid_bars)

            if corp_actions:
                db.execute(delete(CorporateAction).where(CorporateAction.security_id == sec.security_id))
                for ca in corp_actions:
                    db.add(CorporateAction(security_id=sec.security_id, **ca))
                actions_written += len(corp_actions)

            silver_df = pd.DataFrame(
                [
                    {
                        "security_id": sec.security_id,
                        "symbol": sec.canonical_symbol,
                        "trade_date": b["trade_date"],
                        "open_raw": float(b["open_raw"]),
                        "high_raw": float(b["high_raw"]),
                        "low_raw": float(b["low_raw"]),
                        "close_raw": float(b["close_raw"]),
                        "adjusted_close": float(b["adjusted_close"]),
                        "volume": int(b["volume"]),
                        "currency": b["currency"],
                        "adjustment_method": b["adjustment_method"],
                        "delay_status": b["delay_status"],
                        "source_name": b["source_name"],
                    }
                    for b in valid_bars
                ]
            )
            silver_file = cfg.resolved_data_root / "silver" / "daily_bars" / f"{sec.canonical_symbol}_1d.parquet"
            silver_df.to_parquet(silver_file, index=False)
            last_silver = silver_file

        src = db.scalar(select(DataSourceRecord).where(DataSourceRecord.code == "yahoo_chart_eod"))
        if src:
            src.status = "HEALTHY"
            src.last_checked_at = utcnow()
            src.last_success_at = utcnow()

        run.status = "SUCCEEDED"
        run.rows_written = total_written
        run.bronze_uri = str(last_bronze) if last_bronze else None
        run.silver_uri = str(last_silver) if last_silver else None
        run.finished_at = utcnow()
        db.commit()
        return {
            "symbols": per_symbol_counts,
            "rows_written": total_written,
            "corporate_actions_written": actions_written,
            "silver_dir": str(cfg.resolved_data_root / "silver" / "daily_bars"),
        }
    except Exception as exc:
        run.status = "FAILED"
        run.error_summary = str(exc)
        run.finished_at = utcnow()
        db.commit()
        raise


def build_research_dataset(
    db: Session,
    name: str = "us_core_daily",
    symbols: list[str] | None = None,
    adjustment_method: str = "SPLIT_ADJUSTED",
    universe_code: str = "US_CORE_50_STATIC",
    is_pit_universe: bool = False,
    settings: Settings | None = None,
) -> Dataset:
    """
    Materializes a versioned Gold Parquet dataset from validated daily bars (and checks source consistency).
    """
    cfg = settings or get_settings()
    stmt = select(DailyBar).where(DailyBar.adjustment_method == adjustment_method)
    if symbols:
        upper_syms = [s.upper() for s in symbols]
        stmt = stmt.where(DailyBar.symbol.in_(upper_syms))

    bars = db.scalars(stmt.order_by(DailyBar.trade_date.asc(), DailyBar.symbol.asc())).all()
    if not bars:
        raise AquilaError(
            code="DATASET_BUILD_EMPTY",
            message="Cannot build research dataset: no ingested daily bars match the requested universe and adjustment policy.",
            status_code=400,
        )

    sources = sorted({b.source_name for b in bars})
    if len(sources) > 1:
        raise AquilaError(
            code="MIXED_PROVIDER_ERROR",
            message=f"Dataset policy violation: cannot mix undeclared providers in one dataset ({sources}).",
            status_code=400,
        )

    records = [
        {
            "security_id": b.security_id,
            "symbol": b.symbol,
            "trade_date": b.trade_date,
            "open": float(b.open_raw or 0.0),
            "high": float(b.high_raw or 0.0),
            "low": float(b.low_raw or 0.0),
            "close": float(b.close_raw or 0.0),
            "adjusted_close": float(b.adjusted_close or b.close_raw or 0.0),
            "volume": int(b.volume or 0),
            "adjustment_method": b.adjustment_method,
            "source_name": b.source_name,
        }
        for b in bars
    ]
    df = pd.DataFrame(records)
    min_dt: date = df["trade_date"].min()
    max_dt: date = df["trade_date"].max()
    sec_list = sorted(df["symbol"].unique().tolist())

    sig = hashlib.sha256(
        f"{name}|{adjustment_method}|{sources[0]}|{min_dt}|{max_dt}|{len(df)}|{','.join(sec_list)}".encode("utf-8")
    ).hexdigest()
    version = f"v{max_dt.strftime('%Y%m%d')}-{sig[:8]}"

    existing = db.scalar(select(Dataset).where(Dataset.name == name, Dataset.version == version))
    if existing is not None:
        return existing

    gold_path = cfg.resolved_data_root / "gold" / "research_datasets" / f"{name}_{version}.parquet"
    df.to_parquet(gold_path, index=False)

    dataset = Dataset(
        name=name,
        market="US",
        version=version,
        universe_code=universe_code,
        adjustment_method=adjustment_method,
        is_pit_universe=is_pit_universe,
        storage_uri=str(gold_path),
        schema_version="1.0.0",
        source_manifest={
            "provider": sources[0],
            "symbols": sec_list,
            "adjustment_method": adjustment_method,
            "is_pit_universe": is_pit_universe,
            "survivorship_bias_warning": not is_pit_universe,
        },
        date_start=min_dt,
        date_end=max_dt,
        row_count=len(df),
        security_count=len(sec_list),
        content_hash=sig,
    )
    db.add(dataset)
    db.flush()

    db.add(
        QualityCheck(
            dataset_id=dataset.dataset_id,
            check_name="GOLD_DATASET_MANIFEST_VERIFIED",
            severity="INFO",
            status="PASSED",
            checked_rows=len(df),
            failed_rows=0,
            details_json={"version": version, "provider": sources[0], "symbols_count": len(sec_list)},
        )
    )
    db.commit()
    db.refresh(dataset)
    return dataset


def query_parquet_summary_duckdb(parquet_path: str | Path) -> list[dict[str, Any]]:
    """Uses DuckDB zero-copy Parquet scan to summarize coverage & liquidity per symbol."""
    p = Path(parquet_path)
    if not p.exists():
        return []
    safe_uri = p.as_posix().replace("'", "''")
    con = duckdb.connect(database=":memory:")
    try:
        sql = f"""
            SELECT
                symbol,
                COUNT(*) AS bar_count,
                CAST(MIN(trade_date) AS VARCHAR) AS first_date,
                CAST(MAX(trade_date) AS VARCHAR) AS last_date,
                ROUND(AVG(close * volume), 2) AS avg_dollar_volume
            FROM read_parquet('{safe_uri}')
            GROUP BY symbol
            ORDER BY avg_dollar_volume DESC
        """
        df = con.execute(sql).df()
        return df.to_dict(orient="records")
    finally:
        con.close()
