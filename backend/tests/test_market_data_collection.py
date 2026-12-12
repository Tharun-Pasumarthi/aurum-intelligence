"""Unit and DB integration tests for Frankfurter v2, Alpha Vantage, PIT FX & provenance."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.models import (
    Asset,
    Base,
    MarketIndicator,
    MarketPrice,
    RawIngestionPayload,
    SourceFetchLog,
)
from app.db.seed import seed_reference_data
from app.market_data.adapters import (
    AlphaVantageBullionAdapter,
    FrankfurterFXAdapter,
    UnconfiguredIBJAAdapter,
    UnconfiguredMCXAdapter,
)
from app.market_data.collector import MarketDataCollector
from app.market_data.exceptions import (
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderUpstreamError,
    ProviderValidationError,
)
from app.market_data.normalization import TROY_OZ_TO_GRAMS, normalize_to_indian_standard


@pytest.fixture()
async def db_session(tmp_path: Path):
    db_file = tmp_path / "market_collection.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        await seed_reference_data(session)
        yield session

    await engine.dispose()


def test_normalization_math_gold_10g_and_silver_1kg() -> None:
    usdinr = Decimal("85.00")
    gold_usd = Decimal("2650.00")
    silver_usd = Decimal("31.50")

    gold_inr, gold_unit = normalize_to_indian_standard(gold_usd, "USD", "TROY_OZ", "GOLD", usdinr)
    silver_inr, silver_unit = normalize_to_indian_standard(
        silver_usd, "USD", "TROY_OZ", "SILVER", usdinr
    )

    expected_gold = ((gold_usd / TROY_OZ_TO_GRAMS) * Decimal("10") * usdinr).quantize(
        Decimal("0.0001")
    )
    expected_silver = ((silver_usd / TROY_OZ_TO_GRAMS) * Decimal("1000") * usdinr).quantize(
        Decimal("0.0001")
    )

    assert gold_unit == "10G"
    assert silver_unit == "1KG"
    assert gold_inr == expected_gold
    assert silver_inr == expected_silver


@pytest.mark.asyncio
async def test_ibja_and_mcx_unconfigured_adapters_fail_closed() -> None:
    ibja = UnconfiguredIBJAAdapter()
    mcx = UnconfiguredMCXAdapter()

    with pytest.raises(ProviderNotConfiguredError, match="IBJA"):
        await ibja.fetch_daily_reference_rates("GOLD")

    with pytest.raises(ProviderNotConfiguredError, match="MCX"):
        await mcx.fetch_contract_candles("GOLD")


@pytest.mark.asyncio
async def test_frankfurter_v2_rates_schema_and_validation() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v2/rates"
        if "from" in request.url.params:
            return httpx.Response(
                200,
                json=[
                    {"date": "2026-12-07", "base": "USD", "quote": "INR", "rate": 84.60},
                    {"date": "2026-12-08", "base": "USD", "quote": "INR", "rate": 84.85},
                ],
            )
        return httpx.Response(
            200,
            json={"date": "2026-12-08", "base": "USD", "quote": "INR", "rate": 84.85},
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter = FrankfurterFXAdapter(client=client)
    assert adapter.frequency == "DAILY"
    assert adapter.supported_timeframes == ("1d",)

    latest = await adapter.fetch_latest_rate("USD", "INR")
    assert latest.rate == Decimal("84.85")
    assert latest.base_currency == "USD"
    assert latest.quote_currency == "INR"
    assert latest.observation_timestamp.tzinfo == UTC

    hist = await adapter.fetch_historical_rates(
        datetime(2026, 12, 7, tzinfo=UTC).date(),
        datetime(2026, 12, 8, tzinfo=UTC).date(),
    )
    assert len(hist) == 2
    assert hist[0].rate == Decimal("84.60")
    assert hist[1].rate == Decimal("84.85")

    bad_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"unexpected": 1}))
    )
    bad_adapter = FrankfurterFXAdapter(client=bad_client)
    with pytest.raises(ProviderValidationError):
        await bad_adapter.fetch_latest_rate()

    await client.aclose()
    await bad_client.aclose()


@pytest.mark.asyncio
async def test_alphavantage_adapter_spot_history_and_error_handling() -> None:
    no_key_adapter = AlphaVantageBullionAdapter(api_key="")
    with pytest.raises(ProviderNotConfiguredError):
        await no_key_adapter.fetch_spot("GOLD")

    assert AlphaVantageBullionAdapter.supported_timeframes == ("1d", "1w", "1mo")

    def handler(request: httpx.Request) -> httpx.Response:
        fn = request.url.params.get("function")
        sym = request.url.params.get("symbol")
        if fn == "GOLD_SILVER_SPOT" and sym == "GOLD":
            return httpx.Response(
                200,
                json={"symbol": "GOLD", "price": "2655.40", "timestamp": "2026-12-09T12:00:00Z"},
            )
        if fn == "GOLD_SILVER_HISTORY" and sym == "SILVER":
            return httpx.Response(
                200,
                json={
                    "name": "Silver Global Price",
                    "interval": "daily",
                    "unit": "dollars per troy ounce",
                    "data": [
                        {"date": "2026-12-08", "price": "31.45"},
                        {"date": "2026-12-07", "price": "."},
                        {"date": "2026-12-06", "price": "31.10"},
                    ],
                },
            )
        return httpx.Response(503, json={"Error Message": "Service unavailable"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    adapter = AlphaVantageBullionAdapter(api_key="test-key", client=client)

    spot = await adapter.fetch_spot("GOLD")
    assert spot.symbol == "XAUUSD"
    assert spot.close_price == Decimal("2655.40")

    hist = await adapter.fetch_historical("SILVER", interval="daily", limit=10)
    assert len(hist) == 2
    assert hist[0].close_price == Decimal("31.10")

    rate_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"Information": "API rate limit reached"})
        )
    )
    rl_adapter = AlphaVantageBullionAdapter(api_key="test-key", client=rate_client)
    with pytest.raises(ProviderRateLimitError):
        await rl_adapter.fetch_historical("GOLD")

    err_client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(500, text="Internal error"))
    )
    err_adapter = AlphaVantageBullionAdapter(api_key="test-key", client=err_client)
    with pytest.raises(ProviderUpstreamError):
        await err_adapter.fetch_spot("GOLD")

    await client.aclose()
    await rate_client.aclose()
    await err_client.aclose()


@pytest.mark.asyncio
async def test_collector_frankfurter_v2_strict_pit_fx_and_raw_provenance(
    db_session: AsyncSession,
) -> None:
    today = datetime.now(UTC).date()
    d0 = today - timedelta(days=3)  # No FX on d0 -> tests strict no-future-FX fallback!
    d1 = today - timedelta(days=2)
    d2 = today - timedelta(days=1)

    def fx_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {"date": d1.isoformat(), "base": "USD", "quote": "INR", "rate": 84.60},
                {"date": d2.isoformat(), "base": "USD", "quote": "INR", "rate": 84.85},
            ],
        )

    def av_handler(request: httpx.Request) -> httpx.Response:
        sym = request.url.params.get("symbol")
        return httpx.Response(
            200,
            json={
                "name": f"{sym} History",
                "interval": "daily",
                "unit": "dollars per troy ounce",
                "data": [
                    {"date": d0.isoformat(), "price": "2620.00" if sym == "GOLD" else "30.50"},
                    {"date": d1.isoformat(), "price": "2640.00" if sym == "GOLD" else "31.00"},
                    {"date": d2.isoformat(), "price": "2660.00" if sym == "GOLD" else "31.60"},
                ],
            },
        )

    fx_client = httpx.AsyncClient(transport=httpx.MockTransport(fx_handler))
    av_client = httpx.AsyncClient(transport=httpx.MockTransport(av_handler))

    fx_adapter = FrankfurterFXAdapter(client=fx_client)
    av_adapter = AlphaVantageBullionAdapter(api_key="mock-av-key", client=av_client)
    collector = MarketDataCollector(max_stale_age=timedelta(hours=30))

    fx_res = await collector.collect_fx_rates(db_session, fx_adapter, start_date=d1, end_date=d2)
    assert fx_res.status == "SUCCESS"
    assert fx_res.records_saved == 2

    gold_res = await collector.collect_bullion_history(db_session, av_adapter, "GOLD")
    assert gold_res.status == "SUCCESS"
    assert gold_res.records_saved == 3

    # Re-run skips duplicates cleanly
    gold_dup = await collector.collect_bullion_history(db_session, av_adapter, "GOLD")
    assert gold_dup.records_saved == 0
    assert gold_dup.duplicates_skipped == 3

    xau = await db_session.scalar(select(Asset).where(Asset.symbol == "XAUUSD"))
    assert xau is not None
    xau_rows = list(
        await db_session.scalars(
            select(MarketPrice)
            .where(MarketPrice.asset_id == xau.id)
            .order_by(MarketPrice.price_timestamp)
        )
    )
    assert len(xau_rows) == 3

    # d0 had NO FX <= d0 -> MUST NOT leak d1/d2 future FX rate!
    assert xau_rows[0].normalized_inr_price is None
    assert xau_rows[0].normalization_basis == "NONE"
    assert xau_rows[0].data_quality_flags["fx_unavailable"] is True

    # d2 had exact same-date FX alignment
    assert xau_rows[2].fx_observation_date == d2
    assert xau_rows[2].normalization_basis == "SPOT_INR_PARITY"
    assert xau_rows[2].data_quality_flags["fx_exact_date_match"] is True
    assert xau_rows[2].raw_payload_id is not None

    # RawIngestionPayload persisted with SHA-256 hash under conservative HASH_AND_SUMMARY policy
    raw_rows = list(await db_session.scalars(select(RawIngestionPayload)))
    assert len(raw_rows) >= 2
    assert len(raw_rows[0].payload_hash) == 64
    assert raw_rows[0].storage_policy == "HASH_AND_SUMMARY"
    assert raw_rows[0].raw_payload is None
    assert isinstance(raw_rows[0].payload_summary, dict)
    assert raw_rows[0].payload_summary.get("record_count") >= 2

    # MarketIndicator stores calculated parity, never raw HTTP payload dumps
    inds = list(await db_session.scalars(select(MarketIndicator)))
    assert all(i.indicator_name == "CALCULATED_INTL_INR_PARITY" for i in inds)

    # Unsupported intraday timeframe on Alpha Vantage fails closed with zero fabricated candles
    bad_tf_res = await collector.collect_bullion_history(
        db_session, av_adapter, "GOLD", interval="1h"
    )
    assert bad_tf_res.status == "FAILED"
    assert bad_tf_res.records_saved == 0

    # Rate limit failure logged cleanly with secrets redacted
    rl_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                429, json={"Note": "Rate limit reached for apikey=mock-av-key"}
            )
        )
    )
    rl_adapter = AlphaVantageBullionAdapter(api_key="mock-av-key", client=rl_client)
    fail_res = await collector.collect_bullion_history(db_session, rl_adapter, "GOLD")
    assert fail_res.status == "FAILED"
    failed_logs = list(
        await db_session.scalars(select(SourceFetchLog).where(SourceFetchLog.status == "FAILED"))
    )
    assert len(failed_logs) >= 1
    assert all("mock-av-key" not in json.dumps(log.error_message or "") for log in failed_logs)

    await fx_client.aclose()
    await av_client.aclose()
    await rl_client.aclose()
