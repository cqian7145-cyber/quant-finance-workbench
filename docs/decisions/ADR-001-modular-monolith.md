# ADR-001: Modular Monolith with Isolated Compute Workers

## Status
Accepted

## Context
Personal quantitative research requires low operational overhead on a single Windows 11 workstation (16 GB RAM) while integrating conflicting Python ecosystems (`pyqlib`, `tradingagents`, `openbb`, `lancedb`).

## Decision
Build AQUILA as a single FastAPI + React Monorepo backed by PostgreSQL/SQLite and DuckDB/Parquet, while executing Qlib, TradingAgents, and Knowledge-OS RAG in isolated subprocess workers using their dedicated Python interpreters.

## Consequences
Eliminates dependency hell and avoids heavy distributed infrastructure (Kubernetes, Kafka, Celery/Redis) while maintaining clean process isolation and persistent job tracking.
