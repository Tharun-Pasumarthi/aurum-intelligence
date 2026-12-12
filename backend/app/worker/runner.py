"""Background worker & on-demand orchestrator wired to MarketDataCollector and 0002+ schema."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession

from app.alerts.service import evaluate_and_dispatch_alerts
from app.audit.service import record_prediction_audit, resolve_due_predictions
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.seed import seed_reference_data
from app.db.session import get_session_factory
from app.forecasting.engine import train_and_forecast_horizon
from app.macro.service import sync_fred_macro_series
from app.market_data.adapters import AlphaVantageBullionAdapter, FrankfurterFXAdapter
from app.market_data.collector import MarketDataCollector
from app.market_data.service import list_assets
from app.news.service import ingest_and_score_news

logger = logging.getLogger(__name__)


async def run_full_sync_cycle(
    session: AsyncSession,
    settings: Settings,
    *,
    include_forecasts: bool = False,
) -> dict[str, Any]:
    """Execute FX (Frankfurter v2), Bullion (Alpha Vantage), FRED macro, news, audit & alerts."""
    collector = MarketDataCollector()
    fx_adapter = FrankfurterFXAdapter()

    today_utc = datetime.now(UTC).date()
    fx_result = await collector.collect_fx_rates(
        session,
        fx_adapter,
        start_date=today_utc - timedelta(days=120),
        end_date=today_utc,
    )

    bullion_results: dict[str, dict[str, Any]] = {}
    if settings.alphavantage_api_key.strip():
        av_adapter = AlphaVantageBullionAdapter(api_key=settings.alphavantage_api_key.strip())
        for metal in ("GOLD", "SILVER"):
            res = await collector.collect_bullion_history(
                session, av_adapter, metal, interval="daily", limit=120
            )
            bullion_results[metal] = {
                "status": res.status,
                "records_fetched": res.records_fetched,
                "records_saved": res.records_saved,
                "duplicates_skipped": res.duplicates_skipped,
                "error_message": res.error_message,
            }

    macro_res = await sync_fred_macro_series(session, settings)
    news_res = await ingest_and_score_news(session, settings)
    resolved_count = await resolve_due_predictions(session)

    forecasts_created = 0
    if include_forecasts:
        assets = await list_assets(session, market="INTL")
        for asset in assets:
            for horizon in ("1D", "7D", "30D"):
                try:
                    fc = await train_and_forecast_horizon(session, asset, horizon, settings)
                    await record_prediction_audit(session, asset, fc)
                    forecasts_created += 1
                except ValueError as exc:
                    logger.info("Skipping %s/%s forecast: %s", asset.symbol, horizon, exc)

    alerts_dispatched = await evaluate_and_dispatch_alerts(session, settings)
    return {
        "fx": {
            "status": fx_result.status,
            "records_saved": fx_result.records_saved,
            "error_message": fx_result.error_message,
        },
        "bullion": bullion_results,
        "macro": macro_res,
        "news": news_res,
        "resolved_predictions": resolved_count,
        "forecasts_created": forecasts_created,
        "alerts_dispatched": alerts_dispatched,
    }


async def scheduled_sync_job() -> None:
    """Periodic worker task executing ingestion, resolution, forecasting, and alerts."""
    settings = get_settings()
    factory = get_session_factory()
    async with factory() as session:
        await run_full_sync_cycle(session, settings, include_forecasts=True)


async def main() -> None:
    """Start APScheduler worker loop."""
    configure_logging()
    factory = get_session_factory()
    async with factory() as session:
        await seed_reference_data(session)

    await scheduled_sync_job()

    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(scheduled_sync_job, "interval", minutes=30, id="aurum_sync_cycle")
    scheduler.start()

    logger.info("Aurum Intelligence worker started.")
    try:
        while True:
            await asyncio.sleep(60)
    except (KeyboardInterrupt, asyncio.CancelledError):
        scheduler.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
