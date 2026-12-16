# AQUILA Product Requirements Document (`PRD.md`)

- **Product Name:** AQUILA — AI-Powered US Equity Research & Quantitative Workstation
- **Primary Market:** US Common Stocks & US ETFs (NYSE / NASDAQ / NYSE Arca)
- **Research Horizon:** Daily bars, medium-to-low frequency fundamental & factor research
- **Deployment Model:** Local-first, single-user workstation
- **Hard Boundary:** Strictly for research, backtesting, and simulated portfolios. **Zero live order execution, broker write actions, or fund transfers.**

## Core Research Loops

1. **Fundamental Research Loop:** SEC EDGAR Submissions & XBRL Facts → Point-in-Time (`period_end` vs `available_at`) standardization → Financial statements & valuation ratios → Risk & counter-evidence review → Auditable research brief.
2. **Quantitative Research Loop:** Historical bars, corporate actions, and universe membership → Silver/Gold Parquet standardization → Factor definitions & IC/Rank IC evaluation → Time-ordered ML experiments (Baseline, Linear, Ridge, LightGBM via Qlib/scikit-learn) → Cost-aware `next_open` backtesting → Experiment archival (including failed runs).
3. **AI Research Loop:** Research question → Research Director orchestrates read-only tools → Separates `facts`, `calculations`, `hypotheses`, `bull_case`, `bear_case`, `risks`, `unknowns` with traceable `evidence_ids` → Human review & Obsidian export.

## Ten Primary Workstation Modules

1. **Dashboard** — Market session status, data health, watchlist snapshot, active/recent background jobs, experiment & report counts (real database counts; `N/A` when missing, never fake placeholders).
2. **Market** — US benchmark ETFs & indices (`SPY`, `QQQ`, `DIA`, `IWM`), FRED/ALFRED macro series, interactive Lightweight Charts daily OHLCV + SMA/EMA/RSI/MACD, source attribution & delay metadata.
3. **Company** — Overview, Financials (Income, Balance Sheet, Cash Flow), Valuation, Growth & Quality, SEC Filings (`10-K`, `10-Q`, `8-K`), Technicals, AI Research, and Researcher Notes.
4. **Screener** — Parameterized whitelist filter builder (AND/OR groups), universe selector, dataset version snapshot, CSV export.
5. **Factor Lab** — Momentum 20/60, Short-term Reversal 5d, Volatility 20d, Earnings Yield, Book-to-Market, ROE/ROIC, Revenue Growth, Dollar Volume; cross-sectional stats, IC/Rank IC, quantile spreads, turnover, factor correlation matrix, PIT leakage audit.
6. **Model Lab** — Time-ordered Train/Validation/Test splits with Purge/Embargo guard; Baseline, Linear, Ridge, and LightGBM (plus isolated Qlib worker execution); feature importance, OOS IC/MSE, reproducible metadata.
7. **Backtest** — Top-K equal-weight / score-weight daily/weekly/monthly rebalancing, strict `next_open` fill rule, commission & slippage bps, corporate action policy, SPY benchmark comparison, full risk/return table & equity/drawdown charts.
8. **Portfolio** — Simulated cash & positions (`simulation=true`), manual or backtest-imported virtual fills, dividends/splits, deterministic ledger rebuild, GnuCash CSV export.
9. **AI Research** — Read-only tool execution, TradingAgents isolated CLI adapter, structured evidence-backed reports, human approval workflow.
10. **Data & Knowledge** — Data source health, ingestion job runner, Bronze/Silver/Gold dataset registry, data quality checks, Obsidian Markdown export, and LanceDB/BM25 RAG search.
