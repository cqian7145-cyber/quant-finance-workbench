# Quantitative Research & Anti-Bias Policy (`BACKTEST_POLICY.md`)

1. **Point-in-Time Enforcement:** Fundamental factors (`Earnings Yield`, `Book-to-Market`, `ROE`, `ROIC`, `Revenue Growth`) filter `financial_facts` exclusively by `available_at <= as_of_timestamp`. Using `period_end` without `available_at` raises a validation failure.
2. **Chronological Splits & Purge/Embargo:** `train_end < valid_start` and `valid_end < test_start` are enforced at both database constraint and service levels. Forward return labels of horizon `H` trading days apply a minimum `H`-day purge gap across split boundaries so training labels never overlap validation/test returns.
3. **Train-Only Preprocessing:** Cross-sectional winsorization/z-score parameters or global imputers never fit across validation/test windows.
4. **Execution Realism:** Signals computed after market close on `t` execute at `t + 1` market open (`execution_rule = "next_open"`) with configurable `commission_bps` and `slippage_bps`. Same-bar close-to-close zero-cost execution is rejected by default.
5. **Survivorship Bias Disclosure:** Any backtest run on a static current watchlist automatically attaches a `SURVIVORSHIP_BIAS_WARNING` banner and metadata flag distinguishing static universes from historical PIT constituent universes.
