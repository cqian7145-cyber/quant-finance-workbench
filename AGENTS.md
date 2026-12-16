# AQUILA Agent Development Rules

## Product boundaries
- AQUILA is a local-first US equity research workstation.
- V1 supports research, backtesting and simulated portfolios only.
- Never implement live broker order placement, fund transfer or real trading.
- Never claim data is real-time unless the provider and timestamp prove it.

## Engineering rules
- Inspect the existing repository and installed tools before changing anything.
- Never reinstall, delete, reset or recreate existing user services without explicit approval.
- Do not assume an integration exists because a tool is installed.
- Verify versions, ports, API schemas, permissions and license constraints.
- Use adapters; do not couple business logic to vendor-specific response shapes.
- Keep Qlib and TradingAgents in separate Python environments.
- Use Alembic migrations for all PostgreSQL schema changes.
- Do not store market history or large factor matrices as arbitrary JSONB blobs.
- Do not commit .env, API keys, cookies, tokens, databases or market data files.

## Quant research rules
- Every dataset has a version and source manifest.
- Every financial fact has period_end and available_at.
- Every backtest records execution rules, fees, slippage and corporate-action policy.
- Prevent look-ahead bias, survivorship bias and leakage across label windows.
- Never use a future filing or revised macro vintage in a historical decision.
- Preserve failed experiments and their logs.

## AI safety
- AI tools are read-only by default.
- No unrestricted SQL execution.
- No broker trading tools.
- All important claims must reference evidence IDs or source URLs.
- Separate facts, calculations, hypotheses, interpretations and unknowns.

## Delivery discipline
- Add or update tests with every feature.
- Run tests and report exact commands and results.
- Update docs and changelog.
- Do not hide failing tests or replace real data with fake values.
- Use mock data only in tests and label it clearly.
