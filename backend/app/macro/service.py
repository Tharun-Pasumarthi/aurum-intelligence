"""Economic intelligence ingestion & query service backed by EconomicSeries & occurrences."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.redaction import redact_secrets, redact_text
from app.db.models import (
    DataSource,
    EconomicEventOccurrence,
    EconomicObservation,
    EconomicSeries,
    RawIngestionPayload,
    SourceFetchLog,
)
from app.macro.adapters import (
    FRED_SERIES_MAP,
    FREDMacroAdapter,
    MacroObservationDTO,
)
from app.market_data.exceptions import ProviderError


def _hash_payload(payload: object) -> str:
    encoded = json.dumps(redact_secrets(payload), sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def upsert_macro_observations(
    session: AsyncSession,
    series: EconomicSeries,
    observations: list[MacroObservationDTO],
    raw_payload_id=None,
) -> int:
    """Idempotently store released economic observations with PIT vintage metadata."""
    existing_keys = set(
        (
            await session.execute(
                select(EconomicObservation.observation_date, EconomicObservation.revision_no).where(
                    EconomicObservation.series_id == series.id
                )
            )
        ).all()
    )

    saved = 0
    for dto in observations:
        key = (dto.observation_date, dto.revision_no)
        if key in existing_keys:
            continue
        existing_keys.add(key)

        session.add(
            EconomicObservation(
                series_id=series.id,
                raw_payload_id=raw_payload_id,
                observation_date=dto.observation_date,
                released_at=dto.released_at,
                vintage_date=dto.vintage_date,
                value=dto.value,
                unit=dto.unit,
                revision_no=dto.revision_no,
            )
        )
        saved += 1
    await session.commit()
    return saved


async def sync_fred_macro_series(
    session: AsyncSession,
    settings: Settings,
    adapter: FREDMacroAdapter | None = None,
) -> dict[str, object]:
    """Ingest all FRED-backed US macroeconomic series with provenance logging."""
    if adapter is None:
        adapter = FREDMacroAdapter(api_key=settings.fred_api_key)

    fred_source = await session.scalar(select(DataSource).where(DataSource.code == "fred"))
    if fred_source is None:
        return {
            "status": "not_configured",
            "saved": 0,
            "fetched": 0,
            "error": "Missing fred source",
        }

    series_rows = list(
        await session.scalars(
            select(EconomicSeries).where(
                EconomicSeries.series_code.in_(list(FRED_SERIES_MAP.keys()))
            )
        )
    )
    if not series_rows:
        return {"status": "no_series", "saved": 0, "fetched": 0, "error": None}

    started_at = datetime.now(UTC)
    total_fetched = 0
    total_saved = 0
    last_error: str | None = None

    for series in series_rows:
        try:
            dtos = await adapter.fetch_series(series.series_code, unit=series.unit, limit=30)
        except ProviderError as exc:
            last_error = redact_text(str(exc))
            session.add(
                SourceFetchLog(
                    source_id=fred_source.id,
                    job_name=f"macro_sync:fred:{series.series_code}",
                    started_at=started_at,
                    finished_at=datetime.now(UTC),
                    status="FAILED",
                    records_fetched=0,
                    records_saved=0,
                    http_status=getattr(exc, "http_status", None),
                    error_message=last_error,
                )
            )
            await session.commit()
            continue

        total_fetched += len(dtos)
        now_utc = datetime.now(UTC)
        log = SourceFetchLog(
            source_id=fred_source.id,
            job_name=f"macro_sync:fred:{series.series_code}",
            started_at=started_at,
            finished_at=now_utc,
            status="SUCCESS",
            records_fetched=len(dtos),
            records_saved=0,
            http_status=200,
        )
        session.add(log)
        await session.flush()

        raw_recs = [d.raw_provenance for d in dtos]
        raw_rec = RawIngestionPayload(
            source_id=fred_source.id,
            fetch_log_id=log.id,
            request_type="FRED_OBSERVATIONS",
            request_params=redact_secrets({"series_code": series.series_code, "limit": 30}),
            retrieved_at=now_utc,
            payload_hash=_hash_payload(raw_recs),
            response_status=200,
            storage_policy="HASH_AND_SUMMARY",
            payload_summary={"series_code": series.series_code, "record_count": len(dtos)},
            raw_payload=None,
        )
        session.add(raw_rec)
        await session.flush()

        saved = await upsert_macro_observations(session, series, dtos, raw_payload_id=raw_rec.id)
        log.records_saved = saved
        total_saved += saved
        await session.commit()

    status = "ok" if (total_fetched > 0 or last_error is None) else "error"
    return {
        "status": status,
        "fetched": total_fetched,
        "saved": total_saved,
        "error": last_error,
    }


async def get_macro_intelligence(
    session: AsyncSession | None,
    settings: Settings,
    as_of: datetime | None = None,
) -> dict[str, object]:
    """Return macro series observations (with delta & 10Y-2Y spread) + scheduled occurrences."""
    if session is None:
        return {
            "status": "not_connected",
            "message": "Database is not connected.",
            "fred_configured": bool(settings.fred_api_key.strip()),
            "series": [],
            "occurrences": [],
        }

    series_rows = (
        await session.execute(
            select(EconomicSeries, DataSource.code)
            .join(DataSource, EconomicSeries.source_id == DataSource.id)
            .order_by(EconomicSeries.region, EconomicSeries.series_code)
        )
    ).all()

    series_items: list[dict[str, object]] = []
    latest_values: dict[str, dict[str, object]] = {}

    for series, src_code in series_rows:
        obs_stmt = select(EconomicObservation).where(EconomicObservation.series_id == series.id)
        if as_of is not None:
            obs_stmt = obs_stmt.where(EconomicObservation.released_at <= as_of)
        obs_rows = list(
            await session.scalars(
                obs_stmt.order_by(
                    EconomicObservation.observation_date.desc(),
                    EconomicObservation.revision_no.desc(),
                ).limit(2)
            )
        )
        latest = obs_rows[0] if obs_rows else None
        prev = obs_rows[1] if len(obs_rows) > 1 else None
        delta = (latest.value - prev.value) if (latest is not None and prev is not None) else None

        is_configured = (
            bool(settings.fred_api_key.strip()) if src_code == "fred" else src_code == "frankfurter"
        )
        item = {
            "series_code": series.series_code,
            "title": series.title,
            "region": series.region,
            "category": series.category,
            "frequency": series.frequency,
            "unit": series.unit,
            "source_code": src_code,
            "is_configured": is_configured,
            "latest_value": latest.value if latest is not None else None,
            "previous_value": prev.value if prev is not None else None,
            "delta": delta,
            "observation_date": latest.observation_date if latest is not None else None,
            "released_at": latest.released_at if latest is not None else None,
        }
        series_items.append(item)
        if latest is not None:
            latest_values[series.series_code] = item

    if "US_10Y_YIELD" in latest_values and "US_2Y_YIELD" in latest_values:
        y10 = Decimal(str(latest_values["US_10Y_YIELD"]["latest_value"]))
        y2 = Decimal(str(latest_values["US_2Y_YIELD"]["latest_value"]))
        series_items.append(
            {
                "series_code": "US_10Y_2Y_SPREAD",
                "title": "US 10Y - 2Y Treasury Spread (Calculated)",
                "region": "US",
                "category": "YIELD",
                "frequency": "DAILY",
                "unit": "PCT",
                "source_code": "fred",
                "is_configured": bool(settings.fred_api_key.strip()),
                "latest_value": y10 - y2,
                "previous_value": None,
                "delta": None,
                "observation_date": latest_values["US_10Y_YIELD"]["observation_date"],
                "released_at": latest_values["US_10Y_YIELD"]["released_at"],
            }
        )

    occ_rows = (
        await session.execute(
            select(EconomicEventOccurrence, EconomicSeries.series_code, EconomicSeries.region)
            .join(EconomicSeries, EconomicEventOccurrence.series_id == EconomicSeries.id)
            .order_by(EconomicEventOccurrence.scheduled_at.desc())
            .limit(30)
        )
    ).all()
    occurrences = [
        {
            "occurrence_code": occ.occurrence_code,
            "series_code": sc,
            "region": region,
            "title": occ.title,
            "impact_level": occ.impact_level,
            "scheduled_at": occ.scheduled_at,
            "released_at": occ.released_at,
            "status": occ.status,
        }
        for occ, sc, region in occ_rows
    ]

    populated = any(s["latest_value"] is not None for s in series_items)
    status = "ok" if populated else ("configured" if settings.fred_api_key.strip() else "no_data")
    msg = (
        "Point-in-time macroeconomic observations loaded."
        if populated
        else "Macro series metadata seeded; run FRED/FX sync to ingest released observations."
    )
    return {
        "status": status,
        "message": msg,
        "fred_configured": bool(settings.fred_api_key.strip()),
        "series": series_items,
        "occurrences": occurrences,
    }
