# External Tool Integration Matrix & Verification Contracts (`INTEGRATIONS.md`)

## 1. Integration Philosophy

AQUILA acts as the unified workstation and data contract layer rather than re-implementing ten standalone financial applications. Every external tool sits behind an isolated adapter under `adapters/` with explicit health probing, timeout controls, version detection, and graceful degradation.

- **Never mark "installed" as "integrated and active"** — `/api/v1/integrations` probes actual runtime reachability, binary presence, and permissions in real time.
- **Zero live trading** — No adapter exposes order placement, cancellation, modification, or fund transfer.

## 2. Adapter Contract Matrix

| Integration ID | Adapter Module | Protocol | Runtime Dependency | Write Scope | Failure Mode |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `sec_edgar` | `adapters/sec/` | HTTPS REST (`data.sec.gov`) | Built-in (`httpx` + Fair Access rate limiter ≤ 8 req/s + disk cache) | Bronze JSON + Silver SQL/Parquet | Reports `DEGRADED` / `ERROR` with HTTP status; never fabricates filings |
| `fred_alfred` | `adapters/fred/` | HTTPS REST (`api.stlouisfed.org` / public CSV vintage fallback) | Built-in (`httpx`) | Bronze + `market.macro_observations` | Explicit missing-key warning or public series observation fetch with vintage tracking |
| `openbb_odp` | `adapters/openbb/` | Local REST (`/openapi.json`) or isolated Python probe | Optional (`OPENBB_BASE_URL`) | Read-only market/macro ingestion | Marks `INSTALLED_NOT_VERIFIED` or `OFFLINE`; SEC/FRED continue unaffected |
| `qlib_worker` | `workers/qlib/` | Isolated Python subprocess + JSON/Parquet manifest | `D:\QLDownload\anaconda\envs\qlib\python.exe` (`pyqlib==0.9.7`, `lightgbm==4.7.0`) | Writes `data/artifacts/models/` & `predictions/` | Job marked `FAILED` with captured `stderr`; preserves failed experiment log |
| `tradingagents` | `adapters/tradingagents/` | Isolated CLI subprocess (`tradingagents.exe`) + Markdown parser | `D:\QLDownload\anaconda\envs\tradingagents` (`0.7.1`) | Saves `DRAFT` research report + raw Markdown | Falls back to built-in Research Director evidence workflow if CLI unconfigured |
| `metabase_bi` | `adapters/metabase/` | HTTP `/api/health` + JWT Guest Embed URL builder | Optional (`METABASE_BASE_URL`) | Read-only queries against `mart.*` views | UI displays honest connection state and setup instructions |
| `obsidian_rag` | `adapters/knowledge_rag/` | Subprocess `search_kb.py` + guarded Markdown exporter | `D:\Economics-Finance` + `knowledge-os` env | Read-only search; non-overwriting `.md` export | Degrades to local report search if vault path unavailable |
| `knime_etl` | `adapters/knime/` | File/SQL manifest + optional batch CLI | `C:\Users\29644\knime-workspace` | Silver/Gold Parquet & CSV exchange | Manual workflow exchange supported even without KNIME Server |
| `moomoo_opend` | `adapters/moomoo/` | TCP probe (`127.0.0.1:11111`) + read-only quote contract | Optional OpenD gateway | Read-only bars/calendar | Reports `OFFLINE` when OpenD is not running |
| `gnucash_csv` | `adapters/gnucash/` | Double-entry CSV export/import | `C:\Program Files (x86)\gnucash` | Exports CSV to `data/artifacts/reports/` | Never touches user `.gnucash` files directly |
| `fincept_terminal` | `adapters/fincept/` | Manual cross-check & CSV/JSON export notes | `C:\Program Files\FinceptTerminalCommunity` | Read-only reference | Independent desktop app |
| `powerbi_desktop` | `adapters/powerbi/` | PostgreSQL `mart` views & Gold Parquet | `C:\Program Files\Microsoft Power BI Desktop` | Read-only BI consumption | Independent desktop app |
