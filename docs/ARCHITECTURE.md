# AQUILA System Architecture (`ARCHITECTURE.md`)

## Architectural Pattern: Modular Monolith + Isolated Compute Workers

AQUILA avoids premature microservice fragmentation (no Kubernetes, Kafka, or Spark in V1) while strictly isolating heavy scientific Python dependencies:

1. **`apps/web` (React + TypeScript + Vite + Tailwind CSS):** Desktop-grade workstation UI using Lightweight Charts (OHLCV K-line with TradingView attribution) and ECharts (IC curves, quantile bars, equity/drawdown curves, correlation heatmaps).
2. **`apps/api` (FastAPI + SQLAlchemy 2 + Alembic + DuckDB):** Owns REST API contracts (`/api/v1`), entity persistence, whitelist SQL screening, background job scheduling/locking, and read-only AI tool execution.
3. **`adapters/*`:** Vendor-neutral adapters for SEC EDGAR, FRED/ALFRED, Market Data providers, OpenBB ODP, Moomoo OpenD, Metabase, TradingAgents CLI, KNIME, GnuCash CSV, and Obsidian/LanceDB RAG.
4. **`workers/*`:** Isolated task runners for ingestion, factor/analytics computation, Qlib/LightGBM model experiments (`D:\QLDownload\anaconda\envs\qlib\python.exe`), backtesting, and TradingAgents (`tradingagents.exe`).
5. **`data/` (Bronze / Silver / Gold + Artifacts):**
   - **Bronze:** Immutable raw JSON/CSV payloads with retrieval timestamps and source URLs.
   - **Silver:** Normalized Parquet tables (`securities`, `daily_bars`, `fundamentals`, `corporate_actions`) keyed by internal UUID `security_id` and UTC timestamps.
   - **Gold:** Versioned research datasets, factor panels, and feature matrices queried zero-copy via DuckDB.
   - **Artifacts:** Trained model pickles/Boosters, OOS predictions, backtest tear sheets, and Markdown reports.
