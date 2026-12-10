"""Service normalizing International and Indian bullion prices into market_prices & indicators."""

from datetime import datetime
from decimal import Decimal

from app.normalization.calculator import compute_landed_parity
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Asset,
    EconomicEvent,
    EconomicObservation,
    MarketIndicator,
    MarketPrice,
)

METAL_SYMBOLS = {
    "GOLD": ("XAUUSD", "MCX_GOLD"),
    "SILVER": ("XAGUSD", "MCX_SILVER"),
}


async def get_latest_economic_value(
    session: AsyncSession, event_code: str, default: Decimal, as_of: datetime | None = None
) -> Decimal:
    """Fetch most recent released value for an economic event code."""
    event = await session.scalar(
        select(EconomicEvent).where(EconomicEvent.event_code == event_code)
    )
    if event is None:
        return default
    stmt = select(EconomicObservation).where(EconomicObservation.event_id == event.id)
    if as_of is not None:
        stmt = stmt.where(EconomicObservation.released_at <= as_of)
    obs = await session.scalar(stmt.order_by(EconomicObservation.released_at.desc()).limit(1))
    return obs.value if obs is not None else default


async def sync_normalized_prices(
    session: AsyncSession, metal: str, timeframe: str = "1h", limit: int = 200
) -> int:
    """Compute landed parity and India spread on international market_prices & market_indicators."""
    metal_key = metal.upper()
    intl_sym, india_sym = METAL_SYMBOLS[metal_key]
    intl_asset = await session.scalar(select(Asset).where(Asset.symbol == intl_sym))
    india_asset = await session.scalar(select(Asset).where(Asset.symbol == india_sym))
    if intl_asset is None:
        return 0

    intl_rows = list(
        await session.scalars(
            select(MarketPrice)
            .where(MarketPrice.asset_id == intl_asset.id, MarketPrice.timeframe == timeframe)
            .order_by(MarketPrice.price_timestamp.desc())
            .limit(limit)
        )
    )
    if not intl_rows:
        return 0

    india_by_ts: dict[datetime, MarketPrice] = {}
    if india_asset is not None:
        india_rows = await session.scalars(
            select(MarketPrice)
            .where(MarketPrice.asset_id == india_asset.id, MarketPrice.timeframe == timeframe)
            .order_by(MarketPrice.price_timestamp.desc())
            .limit(limit * 2)
        )
        india_by_ts = {r.price_timestamp: r for r in india_rows}

    sorted_india_ts = sorted(india_by_ts.keys())
    usdinr = await get_latest_economic_value(session, "USD_INR", Decimal("84.50"))
    duty_code = "IN_GOLD_DUTY_TOTAL" if metal_key == "GOLD" else "IN_SILVER_DUTY_TOTAL"
    duty_pct = await get_latest_economic_value(session, duty_code, Decimal("6.00"))
    gst_pct = await get_latest_economic_value(session, "IN_BULLION_GST", Decimal("3.00"))

    processed = 0
    for intl_row in intl_rows:
        india_price: Decimal | None = None
        exact = india_by_ts.get(intl_row.price_timestamp)
        if exact is not None:
            india_price = exact.close_price
        elif sorted_india_ts:
            prior = [t for t in sorted_india_ts if t <= intl_row.price_timestamp]
            if prior:
                india_price = india_by_ts[prior[-1]].close_price

        breakdown = compute_landed_parity(
            intl_usd_oz=intl_row.close_price,
            usdinr_rate=usdinr,
            metal=metal_key,
            customs_duty_pct=duty_pct,
            aidc_pct=Decimal("0"),
            gst_pct=gst_pct,
            india_market_inr=india_price,
        )

        intl_row.usdinr_rate = usdinr
        intl_row.normalized_inr_price = breakdown.intl_inr_std_unit
        intl_row.landed_parity_inr = breakdown.landed_parity_inr
        intl_row.premium_discount_pct = breakdown.premium_discount_pct

        # Also persist landed parity indicator
        existing_ind = await session.scalar(
            select(MarketIndicator).where(
                MarketIndicator.asset_id == intl_asset.id,
                MarketIndicator.timeframe == timeframe,
                MarketIndicator.indicator_timestamp == intl_row.price_timestamp,
                MarketIndicator.indicator_name == "LANDED_PARITY_INR",
            )
        )
        if existing_ind is None:
            session.add(
                MarketIndicator(
                    asset_id=intl_asset.id,
                    timeframe=timeframe,
                    indicator_timestamp=intl_row.price_timestamp,
                    indicator_name="LANDED_PARITY_INR",
                    indicator_value=breakdown.landed_parity_inr,
                    currency="INR",
                    unit="10G" if metal_key == "GOLD" else "1KG",
                    metadata_json={
                        "india_market_inr": float(india_price) if india_price else None,
                        "premium_discount_pct": (
                            float(breakdown.premium_discount_pct)
                            if breakdown.premium_discount_pct is not None
                            else None
                        ),
                    },
                )
            )
        else:
            existing_ind.indicator_value = breakdown.landed_parity_inr

        processed += 1

    await session.commit()
    return processed


async def fetch_normalized_prices(
    session: AsyncSession, metal: str, timeframe: str = "1h", limit: int = 200
) -> list[dict[str, object]]:
    """Return ordered normalized price series for dashboard parity views."""
    metal_key = metal.upper()
    intl_sym, india_sym = METAL_SYMBOLS[metal_key]
    intl_asset = await session.scalar(select(Asset).where(Asset.symbol == intl_sym))
    india_asset = await session.scalar(select(Asset).where(Asset.symbol == india_sym))
    if intl_asset is None:
        return []

    rows = list(
        await session.scalars(
            select(MarketPrice)
            .where(
                MarketPrice.asset_id == intl_asset.id,
                MarketPrice.timeframe == timeframe,
                MarketPrice.landed_parity_inr.is_not(None),
            )
            .order_by(MarketPrice.price_timestamp.desc())
            .limit(limit)
        )
    )
    rows.reverse()

    india_by_ts: dict[datetime, MarketPrice] = {}
    if india_asset is not None:
        i_rows = await session.scalars(
            select(MarketPrice)
            .where(MarketPrice.asset_id == india_asset.id, MarketPrice.timeframe == timeframe)
            .order_by(MarketPrice.price_timestamp.desc())
            .limit(limit * 2)
        )
        india_by_ts = {r.price_timestamp: r for r in i_rows}

    out: list[dict[str, object]] = []
    for r in rows:
        ind = india_by_ts.get(r.price_timestamp)
        india_val = float(ind.close_price) if ind else None
        prem_inr = (
            round(india_val - float(r.landed_parity_inr), 4)
            if (india_val is not None and r.landed_parity_inr is not None)
            else None
        )
        out.append(
            {
                "metal": metal_key,
                "timeframe": r.timeframe,
                "timestamp": r.price_timestamp,
                "intl_usd_oz": float(r.close_price),
                "usdinr_rate": float(r.usdinr_rate or 0),
                "intl_inr_std_unit": float(r.normalized_inr_price or 0),
                "landed_parity_inr": float(r.landed_parity_inr or 0),
                "india_market_inr": india_val,
                "premium_discount_inr": prem_inr,
                "premium_discount_pct": (
                    float(r.premium_discount_pct) if r.premium_discount_pct is not None else None
                ),
                "is_stale_india_leg": ind is None,
            }
        )
    return out
