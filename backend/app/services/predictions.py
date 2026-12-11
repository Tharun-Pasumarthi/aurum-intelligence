"""Read-only prediction audit query service (ML inference not yet implemented)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Asset, DataSource, Prediction, PredictionResult


async def get_latest_predictions(
    session: AsyncSession | None,
    symbol: str | None = None,
    horizon: str | None = None,
    limit: int = 20,
) -> dict[str, object]:
    """Return latest stored predictions with mandatory audit fields, or honest empty status."""
    if session is None:
        return {
            "status": "not_connected",
            "ml_engine_status": "not_implemented",
            "message": "Database is not connected; predictions unavailable.",
            "count": 0,
            "predictions": [],
        }

    stmt = (
        select(Prediction, Asset.symbol, PredictionResult, DataSource.code)
        .join(Asset, Prediction.asset_id == Asset.id)
        .outerjoin(PredictionResult, PredictionResult.prediction_id == Prediction.id)
        .outerjoin(DataSource, PredictionResult.resolution_source_id == DataSource.id)
        .order_by(Prediction.prediction_created_at.desc())
        .limit(limit)
    )
    if symbol:
        stmt = stmt.where(Asset.symbol == symbol.upper())
    if horizon:
        stmt = stmt.where(Prediction.horizon == horizon.upper())

    rows = (await session.execute(stmt)).all()
    items = [
        {
            "id": pred.id,
            "symbol": sym,
            "horizon": pred.horizon,
            "prediction_created_at": pred.prediction_created_at,
            "market_price_at_creation": pred.market_price_at_creation,
            "price_currency": pred.price_currency,
            "price_unit": pred.price_unit,
            "target_at": pred.target_at,
            "predicted_price": pred.predicted_price,
            "lower_bound": pred.lower_bound,
            "upper_bound": pred.upper_bound,
            "confidence_level": pred.confidence_level,
            "model_version": pred.model_version,
            "feature_schema_version": pred.feature_schema_version,
            "feature_snapshot": pred.feature_snapshot,
            "status": pred.status,
            "actual_price": res.actual_price if res else None,
            "signed_error": res.signed_error if res else None,
            "absolute_error": res.absolute_error if res else None,
            "percentage_error": res.percentage_error if res else None,
            "direction_correct": res.direction_correct if res else None,
            "within_bounds": res.within_bounds if res else None,
            "actual_price_timestamp": res.actual_price_timestamp if res else None,
            "resolution_source_code": res_src_code,
            "resolution_status": res.resolution_status if res else None,
            "resolved_at": res.resolved_at if res else None,
        }
        for pred, sym, res, res_src_code in rows
    ]

    if items:
        return {
            "status": "ok",
            "ml_engine_status": "not_implemented",
            "message": f"Returned {len(items)} stored prediction audit record(s).",
            "count": len(items),
            "predictions": items,
        }

    return {
        "status": "not_available",
        "ml_engine_status": "not_implemented",
        "message": "ML forecasting models are not implemented yet; no predictions available.",
        "count": 0,
        "predictions": [],
    }
