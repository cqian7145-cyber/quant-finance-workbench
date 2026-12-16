# Phase 0 Environment Inventory (`INVENTORY.md`)

> **Audit Date:** 2026-12-17  
> **Host OS:** Windows 11 (`x86_64-pc-windows-msvc`)  
> **Workspace Path:** `d:\量化金融工作台`  
> **Audit Mode:** Strictly read-only (zero modifications to existing services, containers, volumes, or Conda environments).

## 1. Core Runtime & Toolchain Inventory

| Component | Detected Path / Service | Version / State | Verification Status |
| :--- | :--- | :--- | :--- |
| **Git** | `D:\Program Files\Git\cmd\git.exe` | Configured (`cqian7145-cyber`) | `AVAILABLE` |
| **Python (Base)** | `D:\QLDownload\anaconda\python.exe` | `Python 3.13.9` | `AVAILABLE` |
| **uv** | `uv.exe` (WinGet Astral) | `uv 0.13.6` | `AVAILABLE` |
| **Node.js** | `D:\node\node.exe` | `v24.22.1` | `AVAILABLE` |
| **npm** | `D:\node\npm.ps1` | `11.19.1` | `AVAILABLE` |
| **pnpm** | `C:\Users\29644\AppData\Roaming\npm\pnpm.ps1` | `12.3.4` | `AVAILABLE` |
| **PostgreSQL** | Windows Service `postgresql-x64-19` (`C:\Program Files\PostgreSQL\19`) | Running on TCP `0.0.0.0:5432` (PID 11412); credentials require explicit `.env` configuration | `INSTALLED_NOT_VERIFIED` |
| **Docker Desktop** | `C:\Program Files\Docker\Docker\resources\bin\docker.exe` (`com.docker.service`) | Installed; service currently `Stopped` (Manual start) | `INSTALLED_NOT_VERIFIED` |

## 2. Ten Financial Tools & Knowledge Infrastructure Audit

| Tool | Local Path / Environment | Measured Version / Details | Status | Notes & Next Verification Step |
| :--- | :--- | :--- | :--- | :--- |
| **OpenBB ODP** | `C:\Users\29644\OpenBB\conda\envs\openbb` | `openbb-core==2.0.1`, `openbb-platform-api==2.0.1`, `openbb-mcp-server==2.0.1` | `INSTALLED_NOT_VERIFIED` | REST server (`127.0.0.1:6900`) not active; provider extensions not installed in base OpenBB env (`Failed to import extensions`). AQUILA `OpenBBAdapter` probes `/openapi.json` dynamically and falls back cleanly to official SEC/FRED/authorized market adapters. |
| **Qlib** | `D:\QLDownload\anaconda\envs\qlib` + `D:\qlib` | `pyqlib==0.9.7`, `lightgbm==4.7.0`, `scikit-learn==1.9.1`, `pandas==3.1.2`, `pyarrow==26.0.1` | `AVAILABLE` | Isolated Conda environment verified. Default `~/.qlib/qlib_data` has not yet downloaded Yahoo US bundle; AQUILA exports standardized Silver/Gold Parquet bars directly for Qlib / LightGBM worker runs. |
| **Metabase** | Docker Desktop currently stopped; port `3000` not listening | Container inspection deferred until Docker daemon starts | `INSTALLED_NOT_VERIFIED` | Per safety rules, existing Docker services are untouched. AQUILA provides `mart.*` read-only views and `MetabaseAdapter` health/signed-embed support when `METABASE_BASE_URL` is reachable. |
| **TradingAgents** | `D:\QLDownload\anaconda\envs\tradingagents` + `D:\TradingAgents` | `tradingagents==0.7.1`, CLI at `Scripts\tradingagents.exe` | `AVAILABLE` | Isolated CLI executable verified; invoked via subprocess runner (`adapters/tradingagents/runner.py`) without coupling dependencies into `aquila-api`. |
| **TradingView Lightweight Charts** | `apps/web` (`lightweight-charts` npm package) | Open-source charting library integrated into React UI | `AVAILABLE` | Renders AQUILA API daily bars with visible TradingView attribution; TradingView website is never scraped. |
| **KNIME** | `C:\Users\29644\knime-workspace` + Desktop shortcut | Workspace directory present; CLI batch executor license not assumed | `INSTALLED_NOT_VERIFIED` | Integrated via standardized CSV / Parquet / SQL data exchange contract (`adapters/knime/workflow_runner.py`). |
| **Fincept Terminal** | `C:\Program Files\FinceptTerminalCommunity\FinceptTerminal.exe` | Community Edition desktop binary installed | `AVAILABLE` | Used as external research & verification terminal; internal DataHub is not treated as a public REST dependency. |
| **Moomoo OpenAPI / OpenD** | `C:\Program Files\moomoo` + `AppData\Local\moomoo` | Desktop client installed; OpenD port `11111` not listening | `INSTALLED_NOT_VERIFIED` | Read-only quote/permission probe implemented (`adapters/moomoo/`); zero order placement endpoints exist. |
| **Power BI Desktop** | `C:\Program Files\Microsoft Power BI Desktop` | Installed locally | `AVAILABLE` | Connects read-only to AQUILA `mart` views and Gold Parquet exports (`adapters/powerbi/export_contract.md`). |
| **GnuCash** | `C:\Program Files (x86)\gnucash` | Installed locally | `AVAILABLE` | CSV double-entry export/import mapper (`adapters/gnucash/csv_mapper.py`) from simulated portfolio ledger; never modifies live GnuCash books directly. |
| **Obsidian + Local RAG (LanceDB)** | `D:\Economics-Finance` + `knowledge-os` Conda env | `lancedb==0.42.1`, `duckdb==2.0.1`, `scripts/search_kb.py` (Hybrid Vector + Okapi BM25 fallback) | `AVAILABLE` | Read-only RAG retrieval via `knowledge-os` subprocess and non-destructive Markdown report export to Obsidian vault. |

## 3. Risks & Architectural Decisions from Phase 0

1. **Database Portability & Safety:** Local `postgresql-x64-19` is active on port `5432`, while Docker Desktop is currently stopped. To avoid touching or resetting the user's existing PostgreSQL 19 instance without explicit credentials, AQUILA implements full PostgreSQL multi-schema support (`reference`, `market`, `research`, `ai`, `system`, `mart`) via SQLAlchemy 2 + Alembic **and** supports zero-config local SQLite fallback (`schema_translate_map`) + DuckDB Parquet analytics so the entire workstation runs immediately out-of-the-box and upgrades seamlessly to PostgreSQL once `DATABASE_URL` credentials are provided in `.env`.
2. **Environment Isolation:** `aquila-api` runs in its own `uv`-managed `.venv` (`Python 3.13`), calling `qlib` (`pyqlib==0.9.7`), `tradingagents` (`0.7.1`), and `knowledge-os` (`lancedb==0.42.1`) via isolated subprocess boundaries.
3. **Provider Resilience:** Because OpenBB's local Conda env currently has `openbb-core==2.0.1` without provider extensions installed, AQUILA connects directly to official **SEC EDGAR REST APIs** (`data.sec.gov`), **FRED / ALFRED APIs**, and authorized daily market bar feeds while probing OpenBB `/openapi.json` whenever OpenBB REST is started.
