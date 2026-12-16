# Power BI Desktop Export & Connection Contract (`adapters/powerbi/export_contract.md`)

- **Local Installation:** `C:\Program Files\Microsoft Power BI Desktop`
- **Recommended Connection Surfaces:**
  1. **PostgreSQL Connector:** Connect read-only to schema `mart` (`mart.v_securities_overview`, `mart.v_backtest_leaderboard`, `mart.v_latest_filings`).
  2. **Parquet Connector:** Load versioned Gold Parquet files directly from `data/gold/research_datasets/*.parquet` and `data/gold/feature_matrices/*.parquet` for DAX attribution modeling.
