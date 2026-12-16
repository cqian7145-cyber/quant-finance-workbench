# ADR-003: Strict Prohibition of Live Trading

## Status
Accepted (Non-negotiable V1 Boundary)

## Context
AQUILA is a personal financial research and quantitative engineering workstation, not a registered investment advisor, broker-dealer, or automated execution system.

## Decision
1. No live order placement, modification, cancellation, or fund transfer endpoints exist anywhere in `apps/api` or `adapters/`.
2. All backtest fills and virtual portfolio transactions enforce `simulation = TRUE` via database `CHECK` constraints.
3. AI tools are strictly read-only except for saving `DRAFT` research reports requiring human review.
