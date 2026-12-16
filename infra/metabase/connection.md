# Metabase Connection Guide (`infra/metabase/connection.md`)

1. **Separate Application Database:** Never point Metabase's internal `MB_DB_*` application database to AQUILA's `aquila` database. Keep Metabase's internal metadata DB separate.
2. **Read-Only Mart Connection:** In Metabase Admin -> Databases -> Add Database (PostgreSQL), connect using a read-only user granted `aquila_bi_readonly` targeting the `mart` schema (`mart.v_securities_overview`, `mart.v_backtest_leaderboard`, `mart.v_latest_filings`).
3. **Guest Embedding & MCP:** Configure `METABASE_BASE_URL` and `METABASE_EMBED_SECRET` in `.env` only after verifying your Metabase edition/license.
