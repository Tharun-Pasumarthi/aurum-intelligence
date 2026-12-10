"""Market price persistence and query service backed by assets & market_prices."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Asset, DataSource, MarketPrice
from app.market_data.schemas import MarketObservationDTO


async def list_assets(
    session: AsyncSession, metal: str | None = None, market: str | None = None
) -> list[Asset]:
    """Return active bullion assets optionally filtered by metal and market."""
    stmt = select(Asset).where(Asset.is_active.is_(True))
    if metal:
        stmt = stmt.where(Asset.metal == metal.upper())
    if market:
        stmt = stmt.where(Asset.market == market.upper())
    stmt = stmt.order_by(Asset.symbol)
    return list(await session.scalars(stmt))


async def get_asset_by_symbol(session: AsyncSession, symbol: str) -> Asset | None:
    """Look up a single asset by canonical symbol."""
    return await session.scalar(select(Asset).where(Asset.symbol == symbol.upper()))


async def get_or_create_source(session: AsyncSession, source_code: str) -> DataSource:
    """Resolve DataSource by code, registering a default MARKET source if needed."""
    src = await session.scalar(select(DataSource).where(DataSource.code == source_code))
    if src is None:
        src = DataSource(
            code=source_code,
            name=source_code.title(),
            source_category="MARKET",
            trust_tier=2,
            is_verified=True,
        )
        session.add(src)
        await session.flush()
    return src


async def upsert_candles(
    session: AsyncSession, asset: Asset, timeframe: str, candles: list[MarketObservationDTO]
) -> int:
    """Idempotently upsert OHLCV prices preserving original currency and unit."""
    if not candles:
        return 0

    src_cache: dict[str, DataSource] = {}
    for code in {c.source_code for c in candles}:
        src_cache[code] = await get_or_create_source(session, code)

    timestamps = [c.observation_timestamp for c in candles]
    existing_rows = await session.scalars(
        select(MarketPrice).where(
            MarketPrice.asset_id == asset.id,
            MarketPrice.timeframe == timeframe,
            MarketPrice.price_timestamp.in_(timestamps),
        )
    )
    existing_by_key = {(row.source_id, row.price_timestamp): row for row in existing_rows}

    processed = 0
    for dto in candles:
        src = src_cache[dto.source_code]
        existing = existing_by_key.get((src.id, dto.observation_timestamp))
        if existing is not None:
            existing.open_price = dto.open_price
            existing.high_price = dto.high_price
            existing.low_price = dto.low_price
            existing.close_price = dto.close_price
            existing.volume = dto.volume
            existing.open_interest = dto.open_interest
        else:
            session.add(
                MarketPrice(
                    asset_id=asset.id,
                    source_id=src.id,
                    timeframe=timeframe,
                    price_timestamp=dto.observation_timestamp,
                    open_price=dto.open_price,
                    high_price=dto.high_price,
                    low_price=dto.low_price,
                    close_price=dto.close_price,
                    volume=dto.volume,
                    open_interest=dto.open_interest,
                    original_currency=dto.original_currency,
                    original_unit=dto.original_unit,
                )
            )
        processed += 1

    await session.commit()
    return processed


async def fetch_candles_range(
    session: AsyncSession,
    asset: Asset,
    timeframe: str,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = 500,
) -> list[MarketPrice]:
    """Query ordered market prices for charting and feature generation."""
    stmt = select(MarketPrice).where(
        MarketPrice.asset_id == asset.id,
        MarketPrice.timeframe == timeframe,
    )
    if start:
        stmt = stmt.where(MarketPrice.price_timestamp >= start)
    if end:
        stmt = stmt.where(MarketPrice.price_timestamp <= end)

    rows = list(
        await session.scalars(stmt.order_by(MarketPrice.price_timestamp.desc()).limit(limit))
    )
    rows.reverse()
    return rows


async def get_latest_price(
    session: AsyncSession, asset: Asset, timeframe: str = "1h"
) -> tuple[Decimal, datetime] | None:
    """Return latest close price and UTC timestamp for an asset."""
    row = await session.scalar(
        select(MarketPrice)
        .where(MarketPrice.asset_id == asset.id, MarketPrice.timeframe == timeframe)
        .order_by(MarketPrice.price_timestamp.desc())
        .limit(1)
    )
    if row is None:
        return None
    return row.close_price, row.price_timestamp
