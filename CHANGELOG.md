# Changelog

All notable changes to the **AQUILA** workstation are documented in this file.

## [1.3.0] - 2026-12-21

### Fixed (P0 Quantitative, Accounting & Security Audit Remediations)
- **Backtest Total-Return Execution & MTM Basis Alignment (`data_pipeline.py`, `backtest_engine.py`):** Computed unified daily total-return adjustment ratios (`open_tr = open_raw * (adjusted_close / close_raw)`) so `next_open` fills and close marks share an identical adjustment space, eliminating phantom entry/exit jumps on dividend-paying equities.
- **Split-Restored Historical Market Cap (`data_pipeline.py`, `factor_engine.py`, `screener_service.py`):** Restored pre-split unadjusted share prices via `market.corporate_actions` cumulative split factors (`unadjusted_close * shares_pit`), eliminating 10x–40x historical market-cap and `EP`/`BP` distortions across stock splits; atomic full-history bar replacement prevents split-seam discontinuities.
- **SEC XBRL Duration Disambiguation, TTM Engine & DCF Equity Bridge (`adapters/sec/companyfacts.py`, `CompanyPage.tsx`):** Excluded XBRL dimensional segment breakdowns, separated `Q_SINGLE`, `YTD_6M`, `YTD_9M`, `FY_12M`, and `INSTANT` facts, synthesized exact 4-quarter Point-in-Time TTM flows (`compute_pit_ttm_flow`), and upgraded the 5Y DCF Valuation Sandbox to anchor on PIT TTM Free Cash Flow with a full `EV + Cash - Debt → Diluted Per-Share Intrinsic Value & Margin of Safety` bridge.
- **GIPS Unitized NAV / Time-Weighted Return Ledger (`portfolio_ledger.py`, `PortfolioPage.tsx`):** External `CASH_ADJUST` deposits/withdrawals now mint or redeem portfolio units at pre-flow `unit_nav` without polluting investment return (`TWR`), backed by full chronological timeline replay validation and persisted `research.portfolio_snapshots`.
- **Security Hardening (`security.py`, `ai_config_store.py`, `obsidian_rag.py`, `main.py`):**
  - Canonical `Path.resolve().is_relative_to()` path-traversal block and mandatory `status == "APPROVED"` gate on Obsidian export.
  - Windows current-user **DPAPI (`CryptProtectData`)** encryption at rest for local vault API keys (`data/ai_provider_config.json`).
  - Saved-key exfiltration & SSRF guard on `/api/v1/ai/test` and `/api/v1/ai/config`, plus local cross-site browser CSRF Origin + `X-Aquila-Session-Token` protection.

### Added & Upgraded (P1 Quant Rigor, True L3 Agent & Architecture)
- **DuckDB `ASOF LEFT JOIN` Vectorized PIT Panel & Feature Cache (`factor_engine.py`):** Replaced Python `iterrows()` fundamental matching with DuckDB `ASOF LEFT JOIN` (`decision_ts >= available_at`), activated read-through Gold feature matrix Parquet caching, and batched Screener queries from `2N+1` down to 3 SQL queries.
- **Newey-West HAC t-Statistics & Cross-Sectional Alpha Pipeline (`factor_engine.py`, `model_engine.py`, `workers/qlib/subproc_train.py`):**
  - Added Bartlett-kernel Newey-West HAC `t-stat` (`lag = H - 1`) and time-series mean of daily cross-sectional Spearman correlation matrices.
  - Added intra-day MAD winsorization, GICS sector + log-size OLS orthogonalization, daily cross-sectional Z-score, and cross-sectionally demeaned alpha targets.
  - Upgraded isolated Qlib worker to construct real `qlib.data.dataset.DatasetH` + `DataHandlerLP(StaticDataLoader + CSZScoreNorm)` with multi-fold **Walk-Forward Rolling Retraining** and preemptive child-subprocess cancellation (`JobManager`).
- **FRED Statutory Release-Lag Schedule (`adapters/fred/client.py`):** Full historical ALFRED revision range when `FRED_API_KEY` is configured, and statutory period-end + conservative publication lag (`ESTIMATED_RELEASE_LAG`) in keyless mode so historical PIT queries never leak unreleased monthly/quarterly prints or return empty sets.
- **True L3 Gemini Function-Calling Loop, 10-K Text Extractor & Citation Verifier (`gemini_client.py`, `ai_research.py`, `filing_text.py`):**
  - Added SEC 10-K/10-Q `Item 1A (Risk Factors)` & `Item 7 / Item 2 (MD&A)` HTML chunk extractor (`market.filing_sections`, Alembic migration `0004`).
  - Wired 12 read-only tools with native Gemini `functionDeclarations`, strict `GEMINI_RESPONSE_SCHEMA`, PIT-filtered Obsidian note retrieval, universe-matched backtest lookup, and deterministic `verify_and_sanitize_llm_citations` hallucination scrubbing.
- **Modular Routers, SQLite WAL, SSE Job Stream & Frontend URL Sync (`apps/api/app/api/v1/endpoints/*`, `apps/web/src/*`):** Split 1,806-line `router.py` into 6 domain routers, enabled SQLite `WAL` + programmatic Alembic `upgrade head`, added `/api/v1/jobs/{job_id}/events` SSE stream, end-to-end TypeScript interfaces (`types.ts`), browser History URL sync (`router.ts`), and automatic `ResearchCopilotDrawer` active-symbol synchronization.

## [1.2.1] - 2026-12-17

### Added
- Added **Gemini 4 Hydrogen** (`gemini-4-hydrogen`, 日常任务), **Gemini 4 Neon** (`gemini-4-neon`, 困难任务), **Gemini 4 Carbon** (`gemini-4-carbon`, 困难任务), and **Gemini 3.5 Flash-Lite** (`gemini-3.5-flash-lite`, 批量任务) to the selectable Gemini model list with tier grouping and use-case descriptions in `AiConfigModal`.
- Updated `GeminiAdapter` to skip `thought: true` response parts, use `thinkingConfig.thinkingLevel = "low"` for fast Gemini 4 connection pings, and raise default synthesis timeout to 60s.

## [1.2.0] - 2026-12-17

### Added
- **Native Google Gemini API Integration (`adapters/llm/gemini_client.py` & `AiConfigModal.tsx`):**
  - Added native Google Gemini REST v1beta adapter (`gemini-2.5-flash`, `gemini-2.5-pro`, `gemini-2.5-flash-lite`, `gemini-2.0-flash`) authenticating via `x-goog-api-key` HTTP header with JSON-schema evidence-grounded research synthesis (`[CLAIM-...]` citations).
  - Added git-ignored local vault `data/ai_provider_config.json` + `.env` (`GEMINI_API_KEY`) resolution, strict API key masking (`AIza••••xxxx`), and `/api/v1/ai/config` & `/api/v1/ai/test` latency verification endpoints.
  - Added in-app `shadcn/ui` **Gemini & AI Engine Settings Modal** and separated footer/header telemetry into **`Local Backend API: CONNECTED`** vs **`AI LLM Engine`** status.

## [1.1.0] - 2026-12-17

### Changed & Enhanced
- **shadcn/ui & Framer Motion High-Tech UI Overhaul (`apps/web`):**
  - Added authentic `shadcn/ui` HSL CSS design tokens (obsidian dark carbon + crisp daylight theme), micro-grid radial spotlight backdrop, top specular hairlines, and strict `tabular-nums` monospace alignment.
  - Built reusable `shadcn/ui` + Motion primitives (`SpotlightCard` with cursor-tracking radial aura, `StatCard`, pulsing `Badge`, tactile `Button`, `Input`/`Select`/`Textarea`, `AnimatedTabs` with `layoutId` spring physics, `PageTransition`, and shimmer `Skeleton`).
  - Added global `Ctrl+K` / `⌘K` `CommandPalette` modal for instant keyboard navigation across US equities, historical tickers, SEC CIKs, and all 10 workstation modules.
  - Upgraded `CandlestickChart` with live crosshair OHLCV/SMA HUD bar and `3M`/`6M`/`1Y`/`ALL` timeframe switches, plus glassmorphic `EChartBox` tooltips.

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
