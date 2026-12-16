# Changelog

All notable changes to the **AQUILA** workstation are documented in this file.

## [1.0.0] - 2026-12-17

### Added
- **Phase 0 (Environment Inventory):** Read-only host audit (`docs/INVENTORY.md`, `docs/INTEGRATIONS.md`), complete architecture & policy specs (`docs/*.md`, `AGENTS.md`, ADRs).
- **Phase 1 (Monorepo & Storage):** FastAPI backend, React 18 + TypeScript + Vite frontend, six-schema relational model (`reference`, `market`, `research`, `ai`, `system`, `mart`) with three split Alembic migrations supporting PostgreSQL primary + local SQLite `schema_translate_map` fallback.
- **Phase 2 (Official Data & Data Lake):** SEC EDGAR Submissions & XBRL CompanyFacts adapter (Fair Access throttling, Bronze cache, strict `period_end` vs `available_at` separation), FRED/ALFRED vintage macro adapter, US daily OHLCV & corporate actions adapter, Bronze/Silver/Gold Parquet pipeline, DuckDB zero-copy scanner, and automated data quality checks.
- **Phase 3 (Workstation UI):** Ten primary workstation modules with TradingView Lightweight Charts (including attribution), Apache ECharts, global Ticker/historical-symbol/CIK search, dark/light theme toggle, and collapsible Research Copilot drawer.
- **Phase 4 & 5 (Qlib Worker, Factor Lab & Model Lab):** Nine canonical technical & PIT fundamental factors, cross-sectional IC/Rank IC/quantile/turnover/stability/correlation analytics, chronological Purge/Embargo split guard, Baseline/Linear/Ridge models, and isolated `qlib` Conda subprocess worker (`pyqlib 0.9.7` + `lightgbm 4.7.0`).
- **Phase 6 (Backtest & Simulated Portfolio):** Share-level `next_open` historical backtester with commission & slippage bps, SPY benchmark comparison, survivorship-bias disclosure, deterministic `simulation=true` virtual portfolio ledger (buys, sells, dividends, splits), and GnuCash double-entry CSV export.
- **Phase 7 & 8 (AI Research & Tool Ecosystem):** Read-only 11-tool AI sandbox, `ai.research_evidence` SHA-256 citation ledger, `ai.tool_calls` audit trail, TradingAgents CLI subprocess adapter, Metabase `mart` views & JWT embed helper, KNIME exchange manifest, Moomoo read-only probe, and guarded Obsidian + LanceDB/BM25 RAG integration.
- **Phase 9 (Testing, Ops & Release):** PowerShell operational scripts (`start-dev.ps1`, `stop-dev.ps1`, `health-check.ps1`, `backup.ps1`, `inventory-tools.ps1`), GitHub Actions CI workflow, quant validation test suite, SQL/AI security boundary tests, and API contract integration tests.
