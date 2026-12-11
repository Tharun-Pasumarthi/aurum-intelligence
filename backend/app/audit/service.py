"""Immutable prediction audit recording, due-target resolution, and accuracy summaries."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Asset, MarketPrice, Prediction, PredictionResult
from app.features.pit_builder import FEATURE_SCHEMA_VERSION
from app.forecasting.engine import ForecastOutput
from app.services.prediction_audit import compute_prediction_errors


def _hash_feature_snapshot(snapshot: dict[str, object]) -> str:
    encoded = json.dumps(snapshot, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def record_prediction_audit(
    session: AsyncSession, asset: Asset, forecast: ForecastOutput
) -> Prediction:
    """Persist an immutable Prediction and its initial PENDING PredictionResult row."""
    pred = Prediction(
        asset_id=asset.id,
        model_id=forecast.model_id,
        model_version=forecast.model_version,
        horizon=forecast.horizon,
        prediction_created_at=forecast.prediction_created_at,
        market_price_at_creation=forecast.market_price_at_creation,
        price_currency=forecast.price_currency,
        price_unit=forecast.price_unit,
        target_at=forecast.target_at,
        predicted_price=forecast.predicted_price,
        lower_bound=forecast.lower_bound,
        upper_bound=forecast.upper_bound,
        confidence_level=forecast.confidence_level,
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        feature_snapshot_hash=_hash_feature_snapshot(forecast.feature_snapshot),
        feature_snapshot=forecast.feature_snapshot,
        status="PENDING",
    )
    session.add(pred)
    await session.flush()

    session.add(
        PredictionResult(
            prediction_id=pred.id,
            resolution_status="PENDING",
        )
    )
    await session.commit()
    await session.refresh(pred)
    return pred


async def resolve_due_predictions(session: AsyncSession, now: datetime | None = None) -> int:
    """Resolve PENDING prediction_results whose target_at passed without mutating predictions."""
    ref_now = now or datetime.now(UTC)
    stmt = (
        select(Prediction, PredictionResult)
        .outerjoin(PredictionResult, PredictionResult.prediction_id == Prediction.id)
        .where(
            Prediction.target_at <= ref_now,
            (PredictionResult.id.is_(None)) | (PredictionResult.resolution_status == "PENDING"),
        )
    )
    due_rows = (await session.execute(stmt)).all()
    resolved_count = 0

    for pred, existing_res in due_rows:
        tf = "1h" if pred.horizon == "INTRADAY" else "1d"
        tol = timedelta(hours=4) if tf == "1h" else timedelta(days=2)

        candidates = list(
            await session.scalars(
                select(MarketPrice).where(
                    MarketPrice.asset_id == pred.asset_id,
                    MarketPrice.timeframe == tf,
                    MarketPrice.price_timestamp >= pred.target_at - tol,
                    MarketPrice.price_timestamp <= pred.target_at + tol,
                )
            )
        )

        if not candidates:
            if ref_now - pred.target_at > tol * 2:
                if existing_res is None:
                    session.add(
                        PredictionResult(
                            prediction_id=pred.id,
                            resolution_status="EXPIRED_NO_DATA",
                        )
                    )
                else:
                    existing_res.resolution_status = "EXPIRED_NO_DATA"
                resolved_count += 1
            continue

        closest = min(
            candidates, key=lambda c: abs((c.price_timestamp - pred.target_at).total_seconds())
        )
        metrics = compute_prediction_errors(
            predicted_price=Decimal(pred.predicted_price),
            actual_price=Decimal(closest.close_price),
            market_price_at_creation=Decimal(pred.market_price_at_creation),
            lower_bound=Decimal(pred.lower_bound),
            upper_bound=Decimal(pred.upper_bound),
        )
        if metrics.percentage_error is None:
            continue

        res_row = existing_res or PredictionResult(prediction_id=pred.id)
        res_row.actual_price = Decimal(closest.close_price)
        res_row.signed_error = metrics.signed_error
        res_row.absolute_error = metrics.absolute_error
        res_row.percentage_error = metrics.percentage_error
        res_row.direction_correct = metrics.direction_correct
        res_row.within_bounds = metrics.within_bounds
        res_row.actual_price_timestamp = closest.price_timestamp
        res_row.resolution_source_id = closest.source_id
        res_row.resolution_status = "RESOLVED"
        res_row.resolved_at = ref_now
        if existing_res is None:
            session.add(res_row)
        resolved_count += 1

    if resolved_count:
        await session.commit()
    return resolved_count


async def compute_live_accuracy_summary(
    session: AsyncSession,
    asset_id=None,
    horizon: str | None = None,
    window_days: int = 30,
) -> dict[str, object]:
    """Aggregate error metrics across RESOLVED prediction_results."""
    cutoff = datetime.now(UTC) - timedelta(days=window_days)
    stmt = (
        select(PredictionResult, Prediction)
        .join(Prediction, PredictionResult.prediction_id == Prediction.id)
        .where(
            PredictionResult.resolution_status == "RESOLVED",
            PredictionResult.resolved_at >= cutoff,
        )
    )
    if asset_id is not None:
        stmt = stmt.where(Prediction.asset_id == asset_id)
    if horizon:
        stmt = stmt.where(Prediction.horizon == horizon.upper())

    rows = (await session.execute(stmt)).all()
    if not rows:
        return {
            "sample_count": 0,
            "mae": None,
            "rmse": None,
            "mape": None,
            "directional_accuracy": None,
            "interval_coverage": None,
        }

    abs_errors = [float(res.absolute_error) for res, _ in rows if res.absolute_error is not None]
    pct_errors = [
        float(res.percentage_error) for res, _ in rows if res.percentage_error is not None
    ]
    sq_errors = [e * e for e in abs_errors]
    dir_hits = sum(1 for res, _ in rows if res.direction_correct)
    bound_hits = sum(1 for res, _ in rows if res.within_bounds)

    n = len(rows)
    return {
        "sample_count": n,
        "mae": round(sum(abs_errors) / len(abs_errors), 4) if abs_errors else None,
        "rmse": round(math.sqrt(sum(sq_errors) / len(sq_errors)), 4) if sq_errors else None,
        "mape": round(sum(pct_errors) / len(pct_errors), 4) if pct_errors else None,
        "directional_accuracy": round((dir_hits / n) * 100.0, 2),
        "interval_coverage": round((bound_hits / n) * 100.0, 2),
    }
