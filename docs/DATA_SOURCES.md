# Authorized Data Sources & Compliance (`DATA_SOURCES.md`)

1. **SEC EDGAR (`data.sec.gov`):** Official Submissions (`CIK{cik10}.json`) and XBRL CompanyFacts (`api/xbrl/companyfacts/CIK{cik10}.json`). Enforces descriptive `User-Agent`, token-bucket rate limit (`<= 8 req/sec`, below SEC's 10 req/sec ceiling), exponential backoff, and Bronze disk caching.
2. **FRED / ALFRED (`fred.stlouisfed.org`):** Official Federal Reserve Economic Data API (with `realtime_start` / `realtime_end` vintage parameters when `FRED_API_KEY` is configured) plus public FRED series CSV reader recording `vintage_date = retrieval_date` when operating without an API key.
3. **Market Daily Bars:** Adapter architecture supporting OpenBB ODP, Moomoo OpenD (read-only), Stooq / Yahoo historical EOD feeds for personal research verification, and deterministic Parquet snapshot import. Every bar records `source_id`, `source_timestamp`, `adjustment_method`, and `delay_status` (`EOD_DELAYED`).
