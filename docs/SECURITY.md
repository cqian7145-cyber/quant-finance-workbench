# AI Research, MCP & SQL Security Policy (`SECURITY.md`)

1. **Read-Only Tool Boundary:** AI agents only invoke whitelisted Python read functions (`search_securities`, `get_company_profile`, `get_sec_filings`, `get_financial_facts`, `get_macro_series`, `get_price_bars`, `get_factor_report`, `get_experiment_result`, `get_backtest_report`, `search_research_notes`) plus `save_report_draft` (which writes `status='DRAFT'` only).
2. **Zero Arbitrary SQL:** Neither the Screener nor AI tools accept raw SQL strings. All Screener queries validate field names, operators (`gt`, `gte`, `lt`, `lte`, `eq`, `between`, `in`), and value types against a strict Pydantic whitelist and bind values via SQLAlchemy parameters.
3. **Claim & Evidence Separation:** Every AI report separates `facts`, `calculations`, `hypotheses`, `bull_case`, `bear_case`, `risks`, and `unknowns`, linking numerical claims to `ai.research_evidence` rows containing `source_url`, `dataset_id`, `query_parameters`, and `content_hash`.
4. **Secret Hygiene:** `.env` and provider tokens are never returned by API endpoints, never logged in `ai.tool_calls`, and excluded by `.gitignore`.
