from __future__ import annotations

from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models.entities import (
    DataSourceRecord,
    FactorDefinition,
    Portfolio,
    Security,
    Strategy,
    SymbolHistory,
    UniverseMembership,
    WatchlistItem,
)

# Authentic US 50 Research Observation Stocks + Core Benchmarks (with official 10-digit SEC CIKs)
INITIAL_SECURITIES: list[dict[str, str | None]] = [
    # Benchmarks / ETFs
    {"symbol": "SPY", "name": "SPDR S&P 500 ETF Trust", "cik": "0000884394", "exchange": "NYSE_ARCA", "type": "ETF", "sector": "Index ETF", "industry": "US Large Cap Blend"},
    {"symbol": "QQQ", "name": "Invesco QQQ Trust, Series 1", "cik": "0001067839", "exchange": "NASDAQ", "type": "ETF", "sector": "Index ETF", "industry": "US Large Cap Growth"},
    {"symbol": "DIA", "name": "SPDR Dow Jones Industrial Average ETF Trust", "cik": "0001041130", "exchange": "NYSE_ARCA", "type": "ETF", "sector": "Index ETF", "industry": "US Blue Chip"},
    {"symbol": "IWM", "name": "iShares Russell 2000 ETF", "cik": "0001100663", "exchange": "NYSE_ARCA", "type": "ETF", "sector": "Index ETF", "industry": "US Small Cap"},
    # 50 Core US Observation Equities across GICS Sectors
    {"symbol": "MSFT", "name": "Microsoft Corporation", "cik": "0000789019", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Systems Software"},
    {"symbol": "AAPL", "name": "Apple Inc.", "cik": "0000320193", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Technology Hardware, Storage & Peripherals"},
    {"symbol": "NVDA", "name": "NVIDIA Corporation", "cik": "0001045810", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Semiconductors"},
    {"symbol": "AMZN", "name": "Amazon.com, Inc.", "cik": "0001018724", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Consumer Discretionary", "industry": "Broadline Retail"},
    {"symbol": "GOOGL", "name": "Alphabet Inc.", "cik": "0001652044", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Communication Services", "industry": "Interactive Media & Services"},
    {"symbol": "META", "name": "Meta Platforms, Inc.", "cik": "0001326801", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Communication Services", "industry": "Interactive Media & Services"},
    {"symbol": "BRK-B", "name": "Berkshire Hathaway Inc.", "cik": "0001067983", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Financials", "industry": "Multi-Sector Holdings"},
    {"symbol": "LLY", "name": "Eli Lilly and Company", "cik": "0000059478", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Health Care", "industry": "Pharmaceuticals"},
    {"symbol": "AVGO", "name": "Broadcom Inc.", "cik": "0001730168", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Semiconductors"},
    {"symbol": "JPM", "name": "JPMorgan Chase & Co.", "cik": "0000019617", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Financials", "industry": "Diversified Banks"},
    {"symbol": "TSLA", "name": "Tesla, Inc.", "cik": "0001318605", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Consumer Discretionary", "industry": "Automobile Manufacturers"},
    {"symbol": "WMT", "name": "Walmart Inc.", "cik": "0000104169", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Consumer Staples", "industry": "Consumer Staples Merchandise Retail"},
    {"symbol": "V", "name": "Visa Inc.", "cik": "0001403161", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Financials", "industry": "Transaction & Payment Processing"},
    {"symbol": "XOM", "name": "Exxon Mobil Corporation", "cik": "0000034088", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Energy", "industry": "Integrated Oil & Gas"},
    {"symbol": "UNH", "name": "UnitedHealth Group Incorporated", "cik": "0000731766", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Health Care", "industry": "Managed Health Care"},
    {"symbol": "MA", "name": "Mastercard Incorporated", "cik": "0001141391", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Financials", "industry": "Transaction & Payment Processing"},
    {"symbol": "PG", "name": "The Procter & Gamble Company", "cik": "0000080424", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Consumer Staples", "industry": "Household Products"},
    {"symbol": "COST", "name": "Costco Wholesale Corporation", "cik": "0000909832", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Consumer Staples", "industry": "Consumer Staples Merchandise Retail"},
    {"symbol": "JNJ", "name": "Johnson & Johnson", "cik": "0000200406", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Health Care", "industry": "Pharmaceuticals"},
    {"symbol": "HD", "name": "The Home Depot, Inc.", "cik": "0000354950", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Consumer Discretionary", "industry": "Home Improvement Retail"},
    {"symbol": "ORCL", "name": "Oracle Corporation", "cik": "0001341439", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Systems Software"},
    {"symbol": "ABBV", "name": "AbbVie Inc.", "cik": "0001551152", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Health Care", "industry": "Biotechnology"},
    {"symbol": "BAC", "name": "Bank of America Corporation", "cik": "0000070858", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Financials", "industry": "Diversified Banks"},
    {"symbol": "KO", "name": "The Coca-Cola Company", "cik": "0000021344", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Consumer Staples", "industry": "Soft Drinks & Non-alcoholic Beverages"},
    {"symbol": "NFLX", "name": "Netflix, Inc.", "cik": "0001065280", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Communication Services", "industry": "Movies & Entertainment"},
    {"symbol": "MRK", "name": "Merck & Co., Inc.", "cik": "0000310158", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Health Care", "industry": "Pharmaceuticals"},
    {"symbol": "CVX", "name": "Chevron Corporation", "cik": "0000093410", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Energy", "industry": "Integrated Oil & Gas"},
    {"symbol": "CRM", "name": "Salesforce, Inc.", "cik": "0001108524", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Application Software"},
    {"symbol": "AMD", "name": "Advanced Micro Devices, Inc.", "cik": "0000002488", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Semiconductors"},
    {"symbol": "PEP", "name": "PepsiCo, Inc.", "cik": "0000077476", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Consumer Staples", "industry": "Soft Drinks & Non-alcoholic Beverages"},
    {"symbol": "TMO", "name": "Thermo Fisher Scientific Inc.", "cik": "0000097745", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Health Care", "industry": "Life Sciences Tools & Services"},
    {"symbol": "LIN", "name": "Linde plc", "cik": "0001707925", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Materials", "industry": "Industrial Gases"},
    {"symbol": "ADBE", "name": "Adobe Inc.", "cik": "0000796343", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Application Software"},
    {"symbol": "MCD", "name": "McDonald's Corporation", "cik": "0000063908", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Consumer Discretionary", "industry": "Restaurants"},
    {"symbol": "CSCO", "name": "Cisco Systems, Inc.", "cik": "0000858877", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Communications Equipment"},
    {"symbol": "ABT", "name": "Abbott Laboratories", "cik": "0000001800", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Health Care", "industry": "Health Care Equipment"},
    {"symbol": "WFC", "name": "Wells Fargo & Company", "cik": "0000072971", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Financials", "industry": "Diversified Banks"},
    {"symbol": "GE", "name": "GE Aerospace", "cik": "0000040545", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Industrials", "industry": "Aerospace & Defense"},
    {"symbol": "IBM", "name": "International Business Machines Corporation", "cik": "0000051143", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "IT Consulting & Other Services"},
    {"symbol": "CAT", "name": "Caterpillar Inc.", "cik": "0000018230", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Industrials", "industry": "Construction Machinery & Heavy Transportation"},
    {"symbol": "QCOM", "name": "QUALCOMM Incorporated", "cik": "0000804328", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Semiconductors"},
    {"symbol": "TXN", "name": "Texas Instruments Incorporated", "cik": "0000097476", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Semiconductors"},
    {"symbol": "GS", "name": "The Goldman Sachs Group, Inc.", "cik": "0000886982", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Financials", "industry": "Investment Banking & Brokerage"},
    {"symbol": "INTU", "name": "Intuit Inc.", "cik": "0000896878", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Application Software"},
    {"symbol": "AMGN", "name": "Amgen Inc.", "cik": "0000318154", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Health Care", "industry": "Biotechnology"},
    {"symbol": "ISRG", "name": "Intuitive Surgical, Inc.", "cik": "0001035267", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Health Care", "industry": "Health Care Equipment"},
    {"symbol": "AXP", "name": "American Express Company", "cik": "0000004962", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Financials", "industry": "Consumer Finance"},
    {"symbol": "NOW", "name": "ServiceNow, Inc.", "cik": "0001373715", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Systems Software"},
    {"symbol": "HON", "name": "Honeywell International Inc.", "cik": "0000773840", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Industrials", "industry": "Industrial Conglomerates"},
    {"symbol": "BKNG", "name": "Booking Holdings Inc.", "cik": "0001075531", "exchange": "NASDAQ", "type": "COMMON_STOCK", "sector": "Consumer Discretionary", "industry": "Hotels, Resorts & Cruise Lines"},
    {"symbol": "NEE", "name": "NextEra Energy, Inc.", "cik": "0000753308", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Utilities", "industry": "Electric Utilities"},
    {"symbol": "BLK", "name": "BlackRock, Inc.", "cik": "0002012383", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Financials", "industry": "Asset Management & Custody Banks"},
    {"symbol": "RTX", "name": "RTX Corporation", "cik": "0000101829", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Industrials", "industry": "Aerospace & Defense"},
    {"symbol": "INFA", "name": "Informatica Inc.", "cik": "0001868778", "exchange": "NYSE", "type": "COMMON_STOCK", "sector": "Information Technology", "industry": "Application Software"},
]

CANONICAL_FACTORS: list[dict] = [
    {
        "factor_name": "momentum_20d",
        "display_name": "Momentum 20D",
        "category": "Momentum",
        "description": "Trailing 20-trading-day total close return.",
        "formula": "(Close_t / Close_{t-20}) - 1",
        "input_fields": ["adjusted_close"],
        "lookback_spec": {"window_days": 20},
        "pit_required": False,
    },
    {
        "factor_name": "momentum_60d",
        "display_name": "Momentum 60D",
        "category": "Momentum",
        "description": "Trailing 60-trading-day medium-term trend return.",
        "formula": "(Close_t / Close_{t-60}) - 1",
        "input_fields": ["adjusted_close"],
        "lookback_spec": {"window_days": 60},
        "pit_required": False,
    },
    {
        "factor_name": "reversal_5d",
        "display_name": "Short-Term Reversal 5D",
        "category": "Reversal",
        "description": "Negated trailing 5-trading-day return capturing short-horizon mean reversion.",
        "formula": "-1 * ((Close_t / Close_{t-5}) - 1)",
        "input_fields": ["adjusted_close"],
        "lookback_spec": {"window_days": 5},
        "pit_required": False,
    },
    {
        "factor_name": "volatility_20d",
        "display_name": "Realized Volatility 20D",
        "category": "Volatility",
        "description": "Sample standard deviation of daily returns over trailing 20 trading days (annualized).",
        "formula": "std(r_{t-19..t}) * sqrt(252)",
        "input_fields": ["adjusted_close"],
        "lookback_spec": {"window_days": 20, "annualization": 252},
        "pit_required": False,
    },
    {
        "factor_name": "dollar_volume_20d",
        "display_name": "Log Dollar Volume 20D",
        "category": "Liquidity",
        "description": "Natural log of trailing 20-day mean daily dollar volume (Close * Volume).",
        "formula": "ln(mean_{t-19..t}(Close_raw * Volume))",
        "input_fields": ["close_raw", "volume"],
        "lookback_spec": {"window_days": 20},
        "pit_required": False,
    },
    {
        "factor_name": "earnings_yield_pit",
        "display_name": "Earnings Yield (PIT)",
        "category": "Value",
        "description": "Trailing reported Net Income / Market Cap strictly using SEC XBRL facts where available_at <= decision_time (preserves negative earnings).",
        "formula": "PIT_NetIncome(available_at <= t) / (Close_raw_t * PIT_Shares(available_at <= t))",
        "input_fields": ["close_raw", "NetIncomeLoss", "CommonStockSharesOutstanding"],
        "lookback_spec": {"pit_filter": "available_at <= as_of_date"},
        "pit_required": True,
    },
    {
        "factor_name": "book_to_market_pit",
        "display_name": "Book-to-Market (PIT)",
        "category": "Value",
        "description": "Latest disclosed Stockholders' Equity divided by current market capitalization strictly filtered by SEC filing available_at.",
        "formula": "PIT_StockholdersEquity(available_at <= t) / (Close_raw_t * PIT_Shares(available_at <= t))",
        "input_fields": ["close_raw", "StockholdersEquity", "CommonStockSharesOutstanding"],
        "lookback_spec": {"pit_filter": "available_at <= as_of_date"},
        "pit_required": True,
    },
    {
        "factor_name": "roe_pit",
        "display_name": "Return on Equity (PIT)",
        "category": "Quality",
        "description": "Disclosed Net Income divided by positive Stockholders' Equity strictly using facts available on or before decision date.",
        "formula": "PIT_NetIncome(available_at <= t) / PIT_StockholdersEquity(available_at <= t)",
        "input_fields": ["NetIncomeLoss", "StockholdersEquity"],
        "lookback_spec": {"pit_filter": "available_at <= as_of_date"},
        "pit_required": True,
    },
    {
        "factor_name": "revenue_growth_pit",
        "display_name": "Revenue Growth YoY (PIT)",
        "category": "Growth",
        "description": "Year-over-year revenue growth computed strictly from disclosed SEC XBRL revenue facts available at decision time.",
        "formula": "(PIT_Revenue_latest - PIT_Revenue_prev_year) / abs(PIT_Revenue_prev_year)",
        "input_fields": ["Revenues"],
        "lookback_spec": {"pit_filter": "available_at <= as_of_date"},
        "pit_required": True,
    },
]

DEFAULT_STRATEGIES = [
    {
        "name": "Top-K Equal-Weight Signal Strategy",
        "description": "Ranks universe by model prediction or factor score at close t, executes equal-weight top-K portfolio at t+1 open with explicit commission & slippage.",
        "config": {
            "weighting": "equal_weight",
            "execution_rule": "next_open",
            "long_only": True,
        },
    },
    {
        "name": "Universe Equal-Weight Baseline",
        "description": "Holds all active universe constituents in equal weight, rebalanced periodically at next_open as a naive control baseline.",
        "config": {
            "weighting": "universe_equal_weight",
            "execution_rule": "next_open",
            "long_only": True,
        },
    },
]

DEFAULT_DATA_SOURCES = [
    {
        "code": "sec_edgar",
        "name": "SEC EDGAR Official APIs",
        "category": "Fundamentals & Filings",
        "base_url": "https://data.sec.gov",
        "delay_policy": "OFFICIAL_ACCEPTANCE_TIMESTAMP",
        "license_note": "Public domain US SEC filings; Fair Access <= 10 req/s with descriptive User-Agent.",
    },
    {
        "code": "fred_alfred",
        "name": "Federal Reserve FRED / ALFRED",
        "category": "Macroeconomics",
        "base_url": "https://fred.stlouisfed.org",
        "delay_policy": "RELEASE_VINTAGE_TRACKED",
        "license_note": "Federal Reserve Bank of St. Louis economic series with vintage date tracking.",
    },
    {
        "code": "yahoo_chart_eod",
        "name": "US Daily OHLCV & Corporate Actions (Yahoo Chart EOD)",
        "category": "Market Data (Daily)",
        "base_url": "https://query1.finance.yahoo.com",
        "delay_policy": "EOD_DELAYED",
        "license_note": "End-of-day delayed historical OHLCV, splits & dividends (Qlib-compatible US feed) for personal research.",
    },
    {
        "code": "openbb_odp",
        "name": "OpenBB Open Data Platform",
        "category": "Multi-Provider Gateway",
        "base_url": "http://127.0.0.1:6900",
        "delay_policy": "PROVIDER_DEPENDENT",
        "license_note": "Depends on installed OpenBB V5 provider extensions and user API keys.",
    },
]


def seed_reference_catalog(db: Session) -> None:
    existing_symbols = set(db.scalars(select(Security.canonical_symbol)).all())
    created_securities: list[Security] = []

    for item in INITIAL_SECURITIES:
        sym = str(item["symbol"])
        if sym in existing_symbols:
            continue
        sec = Security(
            canonical_symbol=sym,
            company_name=str(item["name"]),
            cik=item["cik"],
            exchange_code=item["exchange"],
            asset_type=str(item["type"]),
            sector=item["sector"],
            industry=item["industry"],
            currency="USD",
            status="ACTIVE",
        )
        db.add(sec)
        db.flush()
        created_securities.append(sec)

        db.add(
            SymbolHistory(
                security_id=sec.security_id,
                symbol=sym,
                exchange_code=sec.exchange_code,
                valid_from=date(2000, 1, 1),
                valid_to=None,
                source_url=f"https://www.sec.gov/edgar/browse/?CIK={sec.cik}" if sec.cik else None,
            )
        )
        if sec.asset_type == "COMMON_STOCK":
            db.add(
                UniverseMembership(
                    universe_code="US_CORE_50_STATIC",
                    universe_name="AQUILA US 50 Research Observation Pool (Static)",
                    is_pit_historical=False,
                    security_id=sec.security_id,
                    valid_from=date(2015, 1, 1),
                    valid_to=None,
                    source_note="Static observation pool for pipeline & factor research; carries survivorship-bias warning for multi-year backtests.",
                )
            )

    # Seed historical ticker change example: META was FB prior to 2022-06-09
    meta = db.scalar(select(Security).where(Security.canonical_symbol == "META"))
    if meta:
        fb_hist = db.scalar(
            select(SymbolHistory).where(
                SymbolHistory.security_id == meta.security_id,
                SymbolHistory.symbol == "FB",
            )
        )
        if fb_hist is None:
            db.add(
                SymbolHistory(
                    security_id=meta.security_id,
                    symbol="FB",
                    exchange_code="NASDAQ",
                    valid_from=date(2012, 5, 18),
                    valid_to=date(2022, 6, 8),
                    source_url="https://www.sec.gov/edgar/browse/?CIK=0001326801",
                )
            )

    # Seed default core watchlist (first 8 marquee symbols)
    if db.scalar(select(WatchlistItem.item_id).limit(1)) is None:
        for sym, tag in [
            ("MSFT", "Cloud & Enterprise AI Compounder"),
            ("AAPL", "Consumer Ecosystem & Cash Flow"),
            ("NVDA", "Accelerated Computing Infrastructure"),
            ("AMZN", "AWS & Retail Operating Leverage"),
            ("GOOGL", "Search, Cloud & AI Infrastructure"),
            ("META", "Social Graph & Ad Monetization"),
            ("SPY", "S&P 500 Core Benchmark"),
            ("QQQ", "NASDAQ-100 Growth Benchmark"),
        ]:
            sec = db.scalar(select(Security).where(Security.canonical_symbol == sym))
            if sec:
                db.add(
                    WatchlistItem(
                        security_id=sec.security_id,
                        symbol=sym,
                        list_name="Core Watchlist",
                        thesis_tag=tag,
                    )
                )

    # Seed canonical factors
    existing_factors = set(db.scalars(select(FactorDefinition.factor_name)).all())
    for fdef in CANONICAL_FACTORS:
        if fdef["factor_name"] not in existing_factors:
            db.add(FactorDefinition(**fdef))

    # Seed baseline strategies
    existing_strats = set(db.scalars(select(Strategy.name)).all())
    for sdef in DEFAULT_STRATEGIES:
        if sdef["name"] not in existing_strats:
            db.add(Strategy(**sdef))

    # Seed data source catalog
    existing_sources = set(db.scalars(select(DataSourceRecord.code)).all())
    for dsrc in DEFAULT_DATA_SOURCES:
        if dsrc["code"] not in existing_sources:
            db.add(DataSourceRecord(**dsrc))

    # Seed default simulated portfolio ($100,000 virtual cash)
    if db.scalar(select(Portfolio.portfolio_id).limit(1)) is None:
        from decimal import Decimal

        db.add(
            Portfolio(
                name="US Core Paper Portfolio (Simulation)",
                description="Default virtual USD research ledger ($100,000 initial simulated capital). No live broker connectivity.",
                base_currency="USD",
                initial_cash=Decimal("100000.00"),
                status="ACTIVE",
            )
        )

    db.commit()
