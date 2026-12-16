# Database & Storage Design (`DATABASE.md`)

## Multi-Schema Relational Model

AQUILA organizes relational metadata into six logical schemas:

- **`reference`:** `securities`, `symbol_history`, `trading_calendar`, `universe_membership`
- **`market`:** `daily_bars`, `corporate_actions`, `filings`, `financial_facts`, `macro_observations`
- **`research`:** `datasets`, `factor_definitions`, `factor_values`, `experiments`, `strategies`, `backtest_runs`, `backtest_metrics`, `daily_returns`, `simulated_fills`, `portfolios`, `portfolio_transactions`
- **`ai`:** `agent_runs`, `tool_calls`, `research_reports`, `research_evidence`
- **`system`:** `data_sources`, `integrations`, `jobs`, `ingestion_runs`, `quality_checks`, `watchlist_items`, `company_notes`, `saved_screeners`
- **`mart`:** Read-only SQL views (`v_market_latest`, `v_company_fundamentals_pit`, `v_backtest_leaderboard`, `v_portfolio_positions`) dedicated to Metabase and Power BI.

## Dual-Engine Execution (PostgreSQL Primary + SQLite `schema_translate_map` Fallback)

- On **PostgreSQL (`postgresql+psycopg://...`)**, Alembic creates physical schemas (`reference`, `market`, `research`, `ai`, `system`, `mart`) with native UUID, `NUMERIC(28,8)`, `TIMESTAMPTZ`, and `JSONB` columns.
- On **SQLite (`sqlite:///...`)**, SQLAlchemy's `schema_translate_map` maps the logical schemas onto a local single-file SQLite database while preserving identical ORM models, foreign keys, `CHECK (simulation = 1)` constraints, and transactional semantics for zero-daemon local startup and automated CI testing.
