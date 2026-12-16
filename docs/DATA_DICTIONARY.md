# Data Dictionary, Point-in-Time & Quality Rules (`DATA_DICTIONARY.md`)

## Point-in-Time (PIT) Temporal Columns

Every historical record distinguishes:
- `period_end` (`DATE`): End of the accounting or observation period.
- `filed_at` / `release_at` (`TIMESTAMPTZ`): Official public filing or release timestamp.
- `available_at` (`TIMESTAMPTZ`): Earliest timestamp at which a historical decision is permitted to read the record (`available_at <= decision_time`).
- `vintage_date` (`DATE`): Macro revision vintage date (FRED / ALFRED).
- `ingested_at` (`TIMESTAMPTZ`): Local ingestion timestamp in AQUILA.

## Price Adjustment Policies

Every `daily_bars` row and dataset declares `adjustment_method`:
- `RAW`: Unadjusted trade OHLC.
- `SPLIT_ADJUSTED`: Adjusted for stock splits only.
- `TOTAL_RETURN`: Adjusted for both stock splits and cash dividends.

Never concatenate bars from different providers or adjustment policies into a single unversioned series.
