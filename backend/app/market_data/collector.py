"""Point-in-time market data & FX collector with secret redaction and raw provenance."""

from __future__ import annotations

import hashlib
import json
import uuid
from bisect import bisect_right
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redaction import redact_secrets, redact_text
from app.db.models import (
    Asset,
    DataSource,
    EconomicObservation,
    EconomicSeries,
    MarketIndicator,
    MarketPrice,
    RawIngestionPayload,
    SourceFetchLog,
)
from app.market_data.adapters.base import BullionMarketAdapter, FXRateAdapter
from app.market_data.exceptions import ProviderError, ProviderRateLimitError
from app.market_data.normalization import (
    STANDARD_INDIA_TARGET,
    is_observation_stale,
    normalize_to_indian_standard,
)
from app.market_data.schemas import (
    CollectionResult,
    FXRateObservationDTO,
    MarketObservationDTO,
)

METAL_TO_INTL_SYMBOL = {
    "GOLD": "XAUUSD",
    "SILVER": "XAGUSD",
}


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _hash_payload(payload: object) -> str:
    scrubbed = redact_secrets(payload)
    encoded = json.dumps(scrubbed, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _build_payload_summary(payload: object) -> dict[str, Any]:
    """Build a bounded, secret-free provenance summary for HASH_AND_SUMMARY policy."""
    scrubbed = redact_secrets(payload)
    if isinstance(scrubbed, list):
        first_item = scrubbed[0] if scrubbed else None
        last_item = scrubbed[-1] if scrubbed else None
        return {
            "kind": "list",
            "record_count": len(scrubbed),
            "first_keys": sorted(first_item.keys()) if isinstance(first_item, dict) else None,
            "first_record": first_item,
            "last_record": last_item if len(scrubbed) > 1 else None,
        }
    if isinstance(scrubbed, dict):
        data_field = scrubbed.get("data")
        record_count = len(data_field) if isinstance(data_field, list) else None
        return {
            "kind": "dict",
            "keys": sorted(scrubbed.keys()),
            "record_count": record_count,
            "metadata": {k: v for k, v in scrubbed.items() if k != "data"},
        }
    return {"kind": type(scrubbed).__name__, "preview": str(scrubbed)[:256]}


class MarketDataCollector:
    """Orchestrates validated provider ingestion, strict PIT FX parity, and provenance logging."""

    def __init__(
        self,
        max_stale_age: timedelta = timedelta(hours=72),
        store_full_payload: bool = False,
    ) -> None:
        self.max_stale_age = max_stale_age
        self.store_full_payload = store_full_payload

    async def _get_data_source(self, db: AsyncSession, source_code: str) -> DataSource:
        src = await db.scalar(select(DataSource).where(DataSource.code == source_code))
        if src is None:
            raise LookupError(f"DataSource '{source_code}' is not seeded in data_sources.")
        return src

    def _create_fetch_log(
        self,
        db: AsyncSession,
        *,
        source_id: uuid.UUID,
        job_name: str,
        started_at: datetime,
        finished_at: datetime,
        status: str,
        records_fetched: int,
        records_saved: int,
        http_status: int | None = None,
        error_message: str | None = None,
    ) -> SourceFetchLog:
        log = SourceFetchLog(
            source_id=source_id,
            job_name=job_name,
            started_at=_ensure_utc(started_at),
            finished_at=_ensure_utc(finished_at),
            status=status,
            records_fetched=records_fetched,
            records_saved=records_saved,
            http_status=http_status,
            error_message=redact_text(error_message) if error_message else None,
        )
        db.add(log)
        return log

    def _store_raw_payload(
        self,
        db: AsyncSession,
        *,
        source_id: uuid.UUID,
        fetch_log_id: int | None,
        request_type: str,
        request_params: dict[str, object],
        retrieved_at: datetime,
        response_status: int,
        payload: object,
    ) -> RawIngestionPayload:
        scrubbed_params = redact_secrets(request_params)
        scrubbed_payload = redact_secrets(payload)
        storage_policy = "FULL_APPROVED" if self.store_full_payload else "HASH_AND_SUMMARY"

        record = RawIngestionPayload(
            source_id=source_id,
            fetch_log_id=fetch_log_id,
            request_type=request_type,
            request_params=scrubbed_params if isinstance(scrubbed_params, dict) else {},
            retrieved_at=_ensure_utc(retrieved_at),
            payload_hash=_hash_payload(scrubbed_payload),
            response_status=response_status,
            storage_policy=storage_policy,
            payload_summary=_build_payload_summary(scrubbed_payload),
            raw_payload=scrubbed_payload if self.store_full_payload else None,
        )
        db.add(record)
        return record

    async def _record_provider_failure(
        self,
        db: AsyncSession,
        *,
        source_id: uuid.UUID,
        source_code: str,
        job_name: str,
        started_at: datetime,
        exc: ProviderError,
    ) -> CollectionResult:
        http_status = getattr(exc, "http_status", None)
        if http_status is None and isinstance(exc, ProviderRateLimitError):
            http_status = 429
        clean_msg = redact_text(str(exc))

        self._create_fetch_log(
            db,
            source_id=source_id,
            job_name=job_name,
            started_at=started_at,
            finished_at=datetime.now(UTC),
            status="FAILED",
            records_fetched=0,
            records_saved=0,
            http_status=http_status,
            error_message=clean_msg,
        )
        await db.commit()
        return CollectionResult(
            source_code=source_code,
            status="FAILED",
            records_fetched=0,
            records_saved=0,
            duplicates_skipped=0,
            stale_records=0,
            http_status=http_status,
            error_message=clean_msg,
        )

    async def _find_pit_usdinr(
        self,
        db: AsyncSession,
        fx_series_id: uuid.UUID,
        as_of_date: date,
    ) -> tuple[Decimal | None, date | None]:
        """Strictly return USD/INR rate with observation_date <= as_of_date (no future leak)."""
        stmt = (
            select(EconomicObservation)
            .where(
                EconomicObservation.series_id == fx_series_id,
                EconomicObservation.observation_date <= as_of_date,
            )
            .order_by(
                EconomicObservation.observation_date.desc(),
                EconomicObservation.revision_no.desc(),
            )
            .limit(1)
        )
        row = await db.scalar(stmt)
        if row is None:
            return None, None
        return Decimal(row.value), row.observation_date

    async def collect_fx_rates(
        self,
        db: AsyncSession,
        adapter: FXRateAdapter,
        start_date: date | None = None,
        end_date: date | None = None,
        base: str = "USD",
        quote: str = "INR",
    ) -> CollectionResult:
        """Collect daily FX reference rates (Frankfurter v2) and persist with provenance."""
        started_at = datetime.now(UTC)
        src = await self._get_data_source(db, adapter.source_code)
        fx_series = await db.scalar(
            select(EconomicSeries).where(EconomicSeries.series_code == "USD_INR")
        )
        if fx_series is None:
            raise LookupError("EconomicSeries 'USD_INR' must be seeded before FX collection.")

        request_params: dict[str, object] = {
            "base": base,
            "quote": quote,
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
        }
        job_name = f"fx_sync:{adapter.source_code}:{base}{quote}"

        try:
            observations: list[FXRateObservationDTO]
            if start_date is not None and end_date is not None:
                observations = await adapter.fetch_historical_rates(
                    start_date, end_date, base=base, quote=quote
                )
            else:
                observations = [await adapter.fetch_latest_rate(base=base, quote=quote)]
        except ProviderError as exc:
            return await self._record_provider_failure(
                db,
                source_id=src.id,
                source_code=adapter.source_code,
                job_name=job_name,
                started_at=started_at,
                exc=exc,
            )

        now_utc = datetime.now(UTC)
        fetch_log = self._create_fetch_log(
            db,
            source_id=src.id,
            job_name=job_name,
            started_at=started_at,
            finished_at=now_utc,
            status="SUCCESS",
            records_fetched=len(observations),
            records_saved=0,
            http_status=200,
        )
        await db.flush()

        raw_payload_data = [obs.raw_provenance for obs in observations]
        raw_rec = self._store_raw_payload(
            db,
            source_id=src.id,
            fetch_log_id=fetch_log.id,
            request_type="FX_RATES_V2",
            request_params=request_params,
            retrieved_at=now_utc,
            response_status=200,
            payload=raw_payload_data,
        )
        await db.flush()

        existing_dates = set(
            await db.scalars(
                select(EconomicObservation.observation_date).where(
                    EconomicObservation.series_id == fx_series.id,
                    EconomicObservation.revision_no == 0,
                )
            )
        )

        saved = 0
        skipped = 0
        stale = 0
        for obs in observations:
            if is_observation_stale(obs.observation_timestamp, now_utc, self.max_stale_age):
                stale += 1

            if obs.observation_date in existing_dates:
                skipped += 1
                continue

            existing_dates.add(obs.observation_date)
            db.add(
                EconomicObservation(
                    series_id=fx_series.id,
                    raw_payload_id=raw_rec.id,
                    observation_date=obs.observation_date,
                    released_at=obs.observation_timestamp,
                    vintage_date=obs.fetch_timestamp.date(),
                    value=obs.rate,
                    unit="INR_PER_USD",
                    revision_no=0,
                )
            )
            saved += 1

        fetch_log.records_saved = saved
        await db.commit()
        return CollectionResult(
            source_code=adapter.source_code,
            status="SUCCESS",
            records_fetched=len(observations),
            records_saved=saved,
            duplicates_skipped=skipped,
            stale_records=stale,
            http_status=200,
        )

    async def collect_bullion_history(
        self,
        db: AsyncSession,
        adapter: BullionMarketAdapter,
        metal: str,
        interval: str = "daily",
        limit: int = 100,
    ) -> CollectionResult:
        """Collect bullion OHLC/spot history, apply PIT USD/INR parity, and store provenance."""
        started_at = datetime.now(UTC)
        metal_key = metal.strip().upper()
        if metal_key not in METAL_TO_INTL_SYMBOL:
            raise ValueError(f"Unsupported metal '{metal}'. Expected GOLD or SILVER.")

        symbol = METAL_TO_INTL_SYMBOL[metal_key]
        src = await self._get_data_source(db, adapter.source_code)
        asset = await db.scalar(select(Asset).where(Asset.symbol == symbol))
        if asset is None:
            raise LookupError(f"Asset '{symbol}' must be seeded before bullion collection.")
        fx_series = await db.scalar(
            select(EconomicSeries).where(EconomicSeries.series_code == "USD_INR")
        )

        job_name = f"bullion_history:{adapter.source_code}:{symbol}:{interval}"
        request_params: dict[str, object] = {
            "metal": metal_key,
            "symbol": symbol,
            "interval": interval,
            "limit": limit,
        }

        try:
            observations: list[MarketObservationDTO] = await adapter.fetch_historical(
                metal_key, interval=interval, limit=limit
            )
        except ProviderError as exc:
            return await self._record_provider_failure(
                db,
                source_id=src.id,
                source_code=adapter.source_code,
                job_name=job_name,
                started_at=started_at,
                exc=exc,
            )

        now_utc = datetime.now(UTC)
        fetch_log = self._create_fetch_log(
            db,
            source_id=src.id,
            job_name=job_name,
            started_at=started_at,
            finished_at=now_utc,
            status="SUCCESS",
            records_fetched=len(observations),
            records_saved=0,
            http_status=200,
        )
        await db.flush()

        raw_payload_data = {
            "symbol": symbol,
            "interval": interval,
            "data": [obs.raw_provenance for obs in observations],
        }
        raw_rec = self._store_raw_payload(
            db,
            source_id=src.id,
            fetch_log_id=fetch_log.id,
            request_type="BULLION_HISTORY",
            request_params=request_params,
            retrieved_at=now_utc,
            response_status=200,
            payload=raw_payload_data,
        )
        await db.flush()

        timeframes_in_batch = {obs.timeframe for obs in observations}
        existing_mp_keys: set[tuple[str, datetime]] = set()
        existing_ind_keys: set[tuple[str, datetime]] = set()
        if timeframes_in_batch:
            mp_rows = (
                await db.execute(
                    select(MarketPrice.timeframe, MarketPrice.price_timestamp).where(
                        MarketPrice.asset_id == asset.id,
                        MarketPrice.source_id == src.id,
                        MarketPrice.timeframe.in_(timeframes_in_batch),
                    )
                )
            ).all()
            existing_mp_keys = {(tf, _ensure_utc(ts)) for tf, ts in mp_rows}

            ind_rows = (
                await db.execute(
                    select(MarketIndicator.timeframe, MarketIndicator.indicator_timestamp).where(
                        MarketIndicator.asset_id == asset.id,
                        MarketIndicator.timeframe.in_(timeframes_in_batch),
                        MarketIndicator.indicator_name == "CALCULATED_INTL_INR_PARITY",
                    )
                )
            ).all()
            existing_ind_keys = {(tf, _ensure_utc(ts)) for tf, ts in ind_rows}

        fx_dates: list[date] = []
        fx_vals: list[Decimal] = []
        if fx_series is not None:
            fx_hist = (
                await db.execute(
                    select(EconomicObservation.observation_date, EconomicObservation.value)
                    .where(EconomicObservation.series_id == fx_series.id)
                    .order_by(
                        EconomicObservation.observation_date.asc(),
                        EconomicObservation.revision_no.asc(),
                    )
                )
            ).all()
            for fdate, fval in fx_hist:
                if fx_dates and fx_dates[-1] == fdate:
                    fx_vals[-1] = Decimal(fval)
                else:
                    fx_dates.append(fdate)
                    fx_vals.append(Decimal(fval))

        saved = 0
        skipped = 0
        stale = 0
        target_unit = STANDARD_INDIA_TARGET[metal_key][1]

        for obs in observations:
            obs_is_stale = is_observation_stale(
                obs.observation_timestamp, now_utc, self.max_stale_age
            )
            if obs_is_stale:
                stale += 1

            mp_key = (obs.timeframe, obs.observation_timestamp)
            if mp_key in existing_mp_keys:
                skipped += 1
                continue
            existing_mp_keys.add(mp_key)

            obs_date = obs.observation_timestamp.date()
            usdinr_rate: Decimal | None = None
            fx_obs_date: date | None = None
            if fx_dates:
                pos = bisect_right(fx_dates, obs_date) - 1
                if pos >= 0:
                    fx_obs_date = fx_dates[pos]
                    usdinr_rate = fx_vals[pos]

            norm_price: Decimal | None = None
            norm_basis = "NONE"
            if usdinr_rate is not None and fx_obs_date is not None:
                norm_price, _ = normalize_to_indian_standard(
                    obs.close_price,
                    obs.original_currency,
                    obs.original_unit,
                    obs.metal,
                    usdinr_rate,
                )
                norm_basis = "SPOT_INR_PARITY"

            quality_flags = {
                "is_stale": obs_is_stale,
                "fx_unavailable": usdinr_rate is None,
                "fx_exact_date_match": fx_obs_date == obs_date if fx_obs_date else False,
            }

            db.add(
                MarketPrice(
                    asset_id=asset.id,
                    source_id=src.id,
                    raw_payload_id=raw_rec.id,
                    timeframe=obs.timeframe,
                    price_timestamp=obs.observation_timestamp,
                    open_price=obs.open_price,
                    high_price=obs.high_price,
                    low_price=obs.low_price,
                    close_price=obs.close_price,
                    volume=obs.volume,
                    open_interest=obs.open_interest,
                    original_currency=obs.original_currency,
                    original_unit=obs.original_unit,
                    usdinr_rate=usdinr_rate,
                    normalized_inr_price=norm_price,
                    fx_observation_date=fx_obs_date,
                    normalization_basis=norm_basis,
                    data_quality_flags=quality_flags,
                    ingested_at=obs.fetch_timestamp,
                )
            )

            if norm_price is not None and mp_key not in existing_ind_keys:
                existing_ind_keys.add(mp_key)
                db.add(
                    MarketIndicator(
                        asset_id=asset.id,
                        timeframe=obs.timeframe,
                        indicator_timestamp=obs.observation_timestamp,
                        indicator_name="CALCULATED_INTL_INR_PARITY",
                        indicator_value=norm_price,
                        currency="INR",
                        unit=target_unit,
                        metadata_json={
                            "fx_observation_date": (
                                fx_obs_date.isoformat() if fx_obs_date else None
                            ),
                            "source_code": adapter.source_code,
                        },
                    )
                )

            saved += 1

        fetch_log.records_saved = saved
        await db.commit()
        return CollectionResult(
            source_code=adapter.source_code,
            status="SUCCESS",
            records_fetched=len(observations),
            records_saved=saved,
            duplicates_skipped=skipped,
            stale_records=stale,
            http_status=200,
        )
