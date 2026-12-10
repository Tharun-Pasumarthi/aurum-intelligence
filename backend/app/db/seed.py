"""Idempotent reference data seeding for assets, sources, notification channels & series."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Asset, DataSource, EconomicSeries, NotificationChannel

DEFAULT_ASSETS = [
    {
        "symbol": "XAUUSD",
        "name": "International Spot Gold",
        "metal": "GOLD",
        "market": "INTL",
        "exchange": "SPOT",
        "currency": "USD",
        "unit": "TROY_OZ",
        "purity": "999",
    },
    {
        "symbol": "XAGUSD",
        "name": "International Spot Silver",
        "metal": "SILVER",
        "market": "INTL",
        "exchange": "SPOT",
        "currency": "USD",
        "unit": "TROY_OZ",
        "purity": "999",
    },
    {
        "symbol": "MCX_GOLD",
        "name": "MCX Gold Benchmark (10g)",
        "metal": "GOLD",
        "market": "INDIA",
        "exchange": "MCX",
        "currency": "INR",
        "unit": "10G",
        "purity": "999",
    },
    {
        "symbol": "MCX_SILVER",
        "name": "MCX Silver Benchmark (1kg)",
        "metal": "SILVER",
        "market": "INDIA",
        "exchange": "MCX",
        "currency": "INR",
        "unit": "1KG",
        "purity": "999",
    },
]

DEFAULT_SOURCES = [
    {
        "code": "alphavantage",
        "name": "Alpha Vantage Market API",
        "source_category": "MARKET",
        "domain": "alphavantage.co",
        "base_url": "https://www.alphavantage.co",
        "trust_tier": 2,
        "is_verified": True,
        "supported_timeframes": ["1d", "1w", "1mo"],
        "metadata_json": {"required_env": ["ALPHAVANTAGE_API_KEY"]},
    },
    {
        "code": "twelvedata",
        "name": "Twelve Data Market API",
        "source_category": "MARKET",
        "domain": "twelvedata.com",
        "base_url": "https://api.twelvedata.com",
        "trust_tier": 1,
        "is_verified": True,
        "supported_timeframes": ["15m", "1h", "1d"],
        "metadata_json": {"required_env": ["TWELVEDATA_API_KEY"]},
    },
    {
        "code": "kite_mcx",
        "name": "Zerodha Kite Connect (MCX)",
        "source_category": "MARKET",
        "domain": "kite.trade",
        "base_url": "https://api.kite.trade",
        "trust_tier": 1,
        "is_verified": True,
        "supported_timeframes": ["1m", "5m", "15m", "1h", "1d"],
        "metadata_json": {"required_env": ["KITE_API_KEY", "KITE_ACCESS_TOKEN"]},
    },
    {
        "code": "ibja",
        "name": "India Bullion and Jewellers Association (IBJA)",
        "source_category": "MARKET",
        "domain": "ibjarates.com",
        "base_url": "https://ibjarates.com",
        "trust_tier": 1,
        "is_verified": True,
        "supported_timeframes": ["1d"],
        "metadata_json": {"required_env": ["IBJA_AUTHORIZED_FEED"]},
    },
    {
        "code": "frankfurter",
        "name": "Frankfurter FX Reference (ECB v2)",
        "source_category": "FX",
        "domain": "frankfurter.dev",
        "base_url": "https://api.frankfurter.dev/v2",
        "trust_tier": 1,
        "is_verified": True,
        "supported_timeframes": ["1d"],
        "metadata_json": {"required_env": [], "frequency": "DAILY"},
    },
    {
        "code": "fred",
        "name": "Federal Reserve Economic Data (FRED)",
        "source_category": "MACRO",
        "domain": "stlouisfed.org",
        "base_url": "https://api.stlouisfed.org/fred",
        "trust_tier": 1,
        "is_verified": True,
        "supported_timeframes": [],
        "metadata_json": {"required_env": ["FRED_API_KEY"]},
    },
    {
        "code": "rbi",
        "name": "Reserve Bank of India (RBI)",
        "source_category": "MACRO",
        "domain": "rbi.org.in",
        "base_url": "https://www.rbi.org.in",
        "trust_tier": 1,
        "is_verified": True,
        "supported_timeframes": [],
        "metadata_json": {"required_env": []},
    },
    {
        "code": "news_api",
        "name": "Financial News Feed",
        "source_category": "NEWS",
        "domain": "newsapi.org",
        "base_url": "https://newsapi.org",
        "trust_tier": 2,
        "is_verified": True,
        "supported_timeframes": [],
        "metadata_json": {"required_env": ["NEWS_API_KEY"]},
    },
]

DEFAULT_NOTIFICATION_CHANNELS = [
    {
        "code": "telegram",
        "name": "Telegram Bot API",
        "channel_type": "TELEGRAM",
        "is_enabled": True,
        "metadata_json": {"required_env": ["TELEGRAM_BOT_TOKEN"]},
    },
]

DEFAULT_SERIES = [
    ("FED_FUNDS", "Federal Funds Effective Rate", "US", "POLICY_RATE", "DAILY", "PCT", "fred"),
    ("US_CPI_YOY", "US Consumer Price Index (YoY)", "US", "INFLATION", "MONTHLY", "PCT", "fred"),
    ("US_PCE_YOY", "US PCE Price Index (YoY)", "US", "INFLATION", "MONTHLY", "PCT", "fred"),
    ("US_2Y_YIELD", "US 2-Year Treasury Yield", "US", "YIELD", "DAILY", "PCT", "fred"),
    ("US_10Y_YIELD", "US 10-Year Treasury Yield", "US", "YIELD", "DAILY", "PCT", "fred"),
    ("RBI_REPO_RATE", "RBI Policy Repo Rate", "INDIA", "POLICY_RATE", "EVENT", "PCT", "rbi"),
    (
        "IN_CPI_YOY",
        "India Combined CPI Inflation (YoY)",
        "INDIA",
        "INFLATION",
        "MONTHLY",
        "PCT",
        "rbi",
    ),
    (
        "USD_INR",
        "USD/INR Reference Exchange Rate (ECB Daily)",
        "FX",
        "FX",
        "DAILY",
        "INR_PER_USD",
        "frankfurter",
    ),
]


async def seed_reference_data(session: AsyncSession) -> None:
    """Seed reference metadata without inserting fabricated market prices or predictions."""
    for asset_data in DEFAULT_ASSETS:
        exists = await session.scalar(select(Asset).where(Asset.symbol == asset_data["symbol"]))
        if not exists:
            session.add(Asset(**asset_data))

    sources_by_code: dict[str, DataSource] = {}
    for src_data in DEFAULT_SOURCES:
        existing = await session.scalar(
            select(DataSource).where(DataSource.code == src_data["code"])
        )
        if not existing:
            existing = DataSource(**src_data)
            session.add(existing)
            await session.flush()
        sources_by_code[src_data["code"]] = existing

    for ch_data in DEFAULT_NOTIFICATION_CHANNELS:
        ch_exists = await session.scalar(
            select(NotificationChannel).where(NotificationChannel.code == ch_data["code"])
        )
        if not ch_exists:
            session.add(NotificationChannel(**ch_data))

    for code, title, region, category, freq, unit, src_code in DEFAULT_SERIES:
        series = await session.scalar(
            select(EconomicSeries).where(EconomicSeries.series_code == code)
        )
        if not series:
            session.add(
                EconomicSeries(
                    source_id=sources_by_code[src_code].id,
                    series_code=code,
                    title=title,
                    region=region,
                    category=category,
                    frequency=freq,
                    unit=unit,
                )
            )

    await session.commit()
