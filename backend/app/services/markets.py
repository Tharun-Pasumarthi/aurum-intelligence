"""Database-backed market overview, prices, and historical OHLCV query services."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import Asset, DataSource, EconomicObservation, EconomicSeries, MarketPrice

INTRADAY_TIMEFRAMES = frozenset({"1m", "5m", "15m", "1h"})


def _provider_connected_for_market(market: str, settings: Settings) -> bool:
    if market == "INTL":
        return settings.has_intl_market_provider()
    if market == "INDIA":
        return settings.has_india_market_provider()
    return False


def _supported_timeframes_union(settings: Settings, market: str | None) -> list[str]:
    if market in ("INTL", "INDIA"):
        return settings.supported_timeframes_for_market(market)
    tfs = set(settings.supported_timeframes_for_market("INTL")) | set(
        settings.supported_timeframes_for_market("INDIA")
    )
    return sorted(tfs)


async def get_market_overview(
    session: AsyncSession | None,
    settings: Settings,
    metal: str | None = None,
    market: str | None = None,
) -> dict[str, object]:
    """Return latest stored prices per asset distinguishing calculated INR parity from MCX."""
    if session is None:
        return {
            "status": "not_connected",
            "message": "Database is not connected; market data unavailable.",
            "usdinr_rate": None,
            "usdinr_observation_date": None,
            "assets": [],
        }

    stmt = select(Asset).where(Asset.is_active.is_(True)).order_by(Asset.symbol)
    if metal:
        stmt = stmt.where(Asset.metal == metal.upper())
    if market:
        stmt = stmt.where(Asset.market == market.upper())
    assets = list(await session.scalars(stmt))

    usdinr_val = None
    usdinr_date = None
    fx_series = await session.scalar(
        select(EconomicSeries).where(EconomicSeries.series_code == "USD_INR")
    )
    if fx_series is not None:
        fx_obs = await session.scalar(
            select(EconomicObservation)
            .where(EconomicObservation.series_id == fx_series.id)
            .order_by(
                EconomicObservation.observation_date.desc(),
                EconomicObservation.released_at.desc(),
            )
            .limit(1)
        )
        if fx_obs is not None:
            usdinr_val = fx_obs.value
            usdinr_date = fx_obs.observation_date

    items: list[dict[str, object]] = []
    any_data = False
    for asset in assets:
        latest = await session.scalar(
            select(MarketPrice)
            .where(MarketPrice.asset_id == asset.id)
            .order_by(MarketPrice.price_timestamp.desc())
            .limit(1)
        )
        provider_ready = _provider_connected_for_market(asset.market, settings)

        if latest is not None:
            any_data = True
            items.append(
                {
                    "symbol": asset.symbol,
                    "name": asset.name,
                    "metal": asset.metal,
                    "market": asset.market,
                    "exchange": asset.exchange,
                    "currency": latest.original_currency,
                    "unit": latest.original_unit,
                    "purity": asset.purity,
                    "status": "ok",
                    "latest_close": latest.close_price,
                    "timeframe": latest.timeframe,
                    "price_timestamp": latest.price_timestamp,
                    "calculated_intl_inr_parity": (
                        latest.normalized_inr_price if asset.market == "INTL" else None
                    ),
                    "actual_india_market_inr": (
                        latest.close_price if asset.market == "INDIA" else None
                    ),
                    "landed_parity_inr": latest.landed_parity_inr,
                    "premium_discount_pct": latest.premium_discount_pct,
                    "normalization_basis": latest.normalization_basis,
                    "fx_observation_date": latest.fx_observation_date,
                    "data_quality_flags": latest.data_quality_flags,
                }
            )
        else:
            items.append(
                {
                    "symbol": asset.symbol,
                    "name": asset.name,
                    "metal": asset.metal,
                    "market": asset.market,
                    "exchange": asset.exchange,
                    "currency": asset.currency,
                    "unit": asset.unit,
                    "purity": asset.purity,
                    "status": "no_data" if provider_ready else "not_connected",
                    "latest_close": None,
                    "timeframe": None,
                    "price_timestamp": None,
                    "calculated_intl_inr_parity": None,
                    "actual_india_market_inr": None,
                    "landed_parity_inr": None,
                    "premium_discount_pct": None,
                    "normalization_basis": "NONE",
                    "fx_observation_date": None,
                    "data_quality_flags": {},
                }
            )

    if any_data:
        overall = "ok"
        msg = "Market overview loaded from stored market prices."
    elif settings.has_intl_market_provider() or settings.has_india_market_provider():
        overall = "no_data"
        msg = "Market data providers are configured, but no price records have been ingested yet."
    else:
        overall = "not_connected"
        msg = (
            "Market data sources are not connected. Configure provider API credentials in "
            "backend environment variables."
        )

    return {
        "status": overall,
        "message": msg,
        "usdinr_rate": usdinr_val,
        "usdinr_observation_date": usdinr_date,
        "assets": items,
    }


async def get_market_prices(
    session: AsyncSession | None,
    settings: Settings,
    symbol: str | None = None,
    metal: str | None = None,
    market: str | None = None,
    timeframe: str = "1d",
    limit: int = 50,
) -> dict[str, object]:
    """Query latest stored market_prices preserving original currency, units & quality flags."""
    supported = _supported_timeframes_union(settings, market)
    if session is None:
        return {
            "status": "not_connected",
            "message": "Database is not connected; market prices unavailable.",
            "supported_timeframes": supported,
            "count": 0,
            "prices": [],
        }

    stmt = (
        select(MarketPrice, Asset.symbol, Asset.metal, Asset.market, DataSource.code)
        .join(Asset, MarketPrice.asset_id == Asset.id)
        .join(DataSource, MarketPrice.source_id == DataSource.id)
        .where(MarketPrice.timeframe == timeframe)
        .order_by(MarketPrice.price_timestamp.desc())
        .limit(limit)
    )
    if symbol:
        stmt = stmt.where(Asset.symbol == symbol.upper())
    if metal:
        stmt = stmt.where(Asset.metal == metal.upper())
    if market:
        stmt = stmt.where(Asset.market == market.upper())

    rows = (await session.execute(stmt)).all()
    prices = [
        {
            "symbol": sym,
            "metal": row_metal,
            "market": row_market,
            "source_code": src_code,
            "timeframe": mp.timeframe,
            "price_timestamp": mp.price_timestamp,
            "open_price": mp.open_price,
            "high_price": mp.high_price,
            "low_price": mp.low_price,
            "close_price": mp.close_price,
            "volume": mp.volume,
            "open_interest": mp.open_interest,
            "original_currency": mp.original_currency,
            "original_unit": mp.original_unit,
            "usdinr_rate": mp.usdinr_rate,
            "fx_observation_date": mp.fx_observation_date,
            "calculated_intl_inr_parity": (
                mp.normalized_inr_price if row_market == "INTL" else None
            ),
            "actual_india_market_inr": mp.close_price if row_market == "INDIA" else None,
            "landed_parity_inr": mp.landed_parity_inr,
            "premium_discount_pct": mp.premium_discount_pct,
            "normalization_basis": mp.normalization_basis,
            "data_quality_flags": mp.data_quality_flags,
        }
        for mp, sym, row_metal, row_market, src_code in rows
    ]

    if prices:
        return {
            "status": "ok",
            "message": f"Returned {len(prices)} stored market price record(s).",
            "supported_timeframes": supported,
            "count": len(prices),
            "prices": prices,
        }

    configured = settings.has_intl_market_provider() or settings.has_india_market_provider()
    if configured and timeframe in INTRADAY_TIMEFRAMES and timeframe not in supported:
        return {
            "status": "unavailable",
            "message": (
                f"Timeframe '{timeframe}' is unavailable: configured providers support "
                f"{', '.join(supported) or 'none'}. No fabricated intraday candles returned."
            ),
            "supported_timeframes": supported,
            "count": 0,
            "prices": [],
        }

    return {
        "status": "no_data" if configured else "not_connected",
        "message": (
            "No stored price records match the requested filter."
            if configured
            else "Market data sources are not connected; no price records available."
        ),
        "supported_timeframes": supported,
        "count": 0,
        "prices": [],
    }


async def get_market_history(
    session: AsyncSession | None,
    settings: Settings,
    symbol: str,
    timeframe: str = "1d",
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = 200,
) -> dict[str, object]:
    """Query chronological historical OHLCV candles respecting provider timeframe capabilities."""
    if session is None:
        return {
            "symbol": symbol.upper(),
            "timeframe": timeframe,
            "status": "not_connected",
            "message": "Database is not connected; historical prices unavailable.",
            "supported_timeframes": [],
            "original_currency": None,
            "original_unit": None,
            "count": 0,
            "candles": [],
        }

    asset = await session.scalar(select(Asset).where(Asset.symbol == symbol.upper()))
    if asset is None:
        raise LookupError(f"Unknown asset symbol: {symbol}")

    supported = settings.supported_timeframes_for_market(asset.market)
    stmt = (
        select(MarketPrice, DataSource.code)
        .join(DataSource, MarketPrice.source_id == DataSource.id)
        .where(MarketPrice.asset_id == asset.id, MarketPrice.timeframe == timeframe)
    )
    if start is not None:
        stmt = stmt.where(MarketPrice.price_timestamp >= start)
    if end is not None:
        stmt = stmt.where(MarketPrice.price_timestamp <= end)

    rows = (
        await session.execute(stmt.order_by(MarketPrice.price_timestamp.desc()).limit(limit))
    ).all()
    rows.reverse()

    candles = [
        {
            "price_timestamp": mp.price_timestamp,
            "open_price": mp.open_price,
            "high_price": mp.high_price,
            "low_price": mp.low_price,
            "close_price": mp.close_price,
            "volume": mp.volume,
            "open_interest": mp.open_interest,
            "original_currency": mp.original_currency,
            "original_unit": mp.original_unit,
            "source_code": src_code,
            "data_quality_flags": mp.data_quality_flags,
        }
        for mp, src_code in rows
    ]

    if candles:
        status_val = "ok"
        msg = f"Loaded {len(candles)} historical candle(s) for {asset.symbol}."
    elif _provider_connected_for_market(asset.market, settings):
        if timeframe in INTRADAY_TIMEFRAMES and timeframe not in supported:
            status_val = "unavailable"
            msg = (
                f"Intraday timeframe '{timeframe}' is unavailable for {asset.symbol}: "
                f"connected provider supports {', '.join(supported) or 'none'}."
            )
        else:
            status_val = "no_data"
            msg = f"Provider configured for {asset.market}, but no historical candles stored yet."
    else:
        status_val = "not_connected"
        msg = f"Data source for {asset.symbol} ({asset.market}) is not connected."

    return {
        "symbol": asset.symbol,
        "timeframe": timeframe,
        "status": status_val,
        "message": msg,
        "supported_timeframes": supported,
        "original_currency": asset.currency,
        "original_unit": asset.unit,
        "count": len(candles),
        "candles": candles,
    }
