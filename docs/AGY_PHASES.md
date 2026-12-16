# AGY Phased Delivery Blueprint (`AGY_PHASES.md`)

| Phase | Scope | Deliverables | Verification Gate |
| :--- | :--- | :--- | :--- |
| **Phase 0** | Environment Inventory | `docs/INVENTORY.md`, `docs/INTEGRATIONS.md` | Read-only audit of 10 tools & local services |
| **Phase 1** | Monorepo Skeleton & DB | `apps/api`, `apps/web`, Alembic migrations, `/health`, `/integrations` | API + DB migrations + health tests pass |
| **Phase 2** | Master Data & Official Feeds | `adapters/sec`, `adapters/fred`, `adapters/market_data`, Bronze/Silver/Gold Parquet, Quality checks | End-to-end `MSFT`, `SPY`, `QQQ` + 50-stock universe verified |
| **Phase 3** | Market & Company Workstation | Dashboard, Market, Company (8 tabs), Lightweight Charts, Watchlist & Notes | Real API data rendered with timestamps & attribution |
| **Phase 4** | Qlib Worker & Experiment Registry | `workers/qlib`, dataset versioning, reproducible experiment artifacts | Isolated Qlib/LightGBM experiment runs & logs artifacts |
| **Phase 5** | Factor Lab & Model Lab | 8 canonical factors, IC/Rank IC, quantiles, correlation, Purge/Embargo splits | PIT & leakage unit tests pass |
| **Phase 6** | Backtest & Simulated Portfolio | `next_open` backtester with costs/benchmark + `simulation=true` ledger | Hand-calculated return/drawdown/cost tests pass |
| **Phase 7** | AI Research & TradingAgents | Read-only tools, evidence ledger, Research Director, `tradingagents` CLI adapter | Structured draft + evidence citations + tool audit logs |
| **Phase 8** | Peripheral Tool Adapters | Metabase `mart` views/embed, KNIME ETL, GnuCash CSV, Obsidian/LanceDB RAG | Graceful degradation & contract tests pass |
| **Phase 9** | Stability, Scripts & Release | PowerShell ops scripts, backup/restore, security tests, README, CHANGELOG | Full Pytest + Vitest + E2E verification & GitHub push |
