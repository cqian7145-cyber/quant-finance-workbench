# ADR-002: Hybrid PostgreSQL + Parquet + DuckDB + LanceDB Storage

## Status
Accepted

## Context
Storing large OHLCV panels and factor matrices inside relational JSONB columns degrades analytical performance, whereas storing transactional ledgers or job locks in flat Parquet files lacks ACID guarantees.

## Decision
- **PostgreSQL (with SQLite `schema_translate_map` local fallback):** Transactional metadata, securities master, SEC filing/fact index, jobs, experiments, simulated portfolio ledger, AI evidence, and `mart` BI views.
- **Parquet (Bronze/Silver/Gold):** Historical daily bars, factor matrices, model features, and backtest return series.
- **DuckDB:** Zero-copy analytical SQL over Silver/Gold Parquet datasets.
- **LanceDB (`D:\Economics-Finance\.lancedb`):** Strictly for unstructured research notes and textbook document retrieval, never for OHLCV or financial accounting numbers.
