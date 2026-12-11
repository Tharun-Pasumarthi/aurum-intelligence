"""Walk-forward historical evaluation and backtesting persisted on ml_models."""

import math
from datetime import UTC, datetime
from pathlib import Path

import joblib
import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import compute_live_accuracy_summary
from app.core.config import Settings
from app.db.models import Asset, MLModel
from app.features.pit_builder import FEATURE_COLUMNS, FEATURE_SCHEMA_VERSION, load_pit_feature_frame
from app.forecasting.engine import HorizonRegressor, get_horizon_spec, prepare_supervised_dataset


def run_walk_forward_backtest_frame(
    feature_df: pd.DataFrame,
    step_bars: int,
    strategy_type: str = "WALK_FORWARD_EXPANDING",
    n_folds: int = 4,
    rolling_window_size: int = 60,
) -> dict[str, object]:
    """Execute leak-free walk-forward evaluation on a PIT feature matrix."""
    x_df, y_series = prepare_supervised_dataset(feature_df, step_bars)
    close_prices = feature_df["close"].iloc[: len(x_df)].to_numpy(dtype=float)
    timestamps = feature_df["timestamp"].iloc[: len(x_df)].tolist()

    total = len(x_df)
    min_train = max(25, total // 3)
    usable = total - min_train - step_bars
    if usable < n_folds * 3:
        raise ValueError(
            f"Insufficient samples ({total}) for {n_folds}-fold walk-forward backtest."
        )

    fold_size = usable // n_folds
    fold_metrics: list[dict[str, object]] = []
    all_abs_err: list[float] = []
    all_sq_err: list[float] = []
    all_pct_err: list[float] = []
    all_dir_hits: list[int] = []
    all_bound_hits: list[int] = []
    last_model = HorizonRegressor(use_xgb=False)

    for fold_idx in range(n_folds):
        test_start = min_train + step_bars + fold_idx * fold_size
        test_end = test_start + fold_size if fold_idx < n_folds - 1 else total
        train_end = test_start - step_bars
        train_start = (
            max(0, train_end - rolling_window_size)
            if strategy_type == "WALK_FORWARD_ROLLING"
            else 0
        )

        x_train = x_df.iloc[train_start:train_end].to_numpy(dtype=float)
        y_train = y_series.iloc[train_start:train_end].to_numpy(dtype=float)
        if len(x_train) < 15 or test_end <= test_start:
            continue

        model = HorizonRegressor(use_xgb=len(x_train) >= 35)
        model.fit(x_train, y_train)
        last_model = model

        fold_abs: list[float] = []
        fold_sq: list[float] = []
        fold_pct: list[float] = []
        fold_dir: list[int] = []
        fold_bounds: list[int] = []

        for idx in range(test_start, test_end):
            x_row = x_df.iloc[[idx]].to_numpy(dtype=float)
            pred_ret, low_ret, high_ret = model.predict_return_with_bounds(x_row)
            base_price = close_prices[idx]
            actual_ret = float(y_series.iloc[idx])

            pred_price = base_price * (1.0 + pred_ret)
            low_price = base_price * (1.0 + low_ret)
            high_price = base_price * (1.0 + high_ret)
            actual_price = base_price * (1.0 + actual_ret)

            err = abs(actual_price - pred_price)
            pct = (err / actual_price) * 100.0 if actual_price > 0 else 0.0
            fold_abs.append(err)
            fold_sq.append(err * err)
            fold_pct.append(pct)
            fold_dir.append(1 if ((pred_ret >= 0) == (actual_ret >= 0)) else 0)
            fold_bounds.append(1 if (low_price <= actual_price <= high_price) else 0)

        n = len(fold_abs)
        fold_metrics.append(
            {
                "fold": fold_idx + 1,
                "train_samples": int(len(x_train)),
                "test_samples": n,
                "test_start": timestamps[test_start].isoformat(),
                "test_end": timestamps[test_end - 1].isoformat(),
                "mae": round(sum(fold_abs) / n, 4),
                "rmse": round(math.sqrt(sum(fold_sq) / n), 4),
                "mape": round(sum(fold_pct) / n, 4),
                "directional_accuracy": round((sum(fold_dir) / n) * 100.0, 2),
                "interval_coverage": round((sum(fold_bounds) / n) * 100.0, 2),
            }
        )
        all_abs_err.extend(fold_abs)
        all_sq_err.extend(fold_sq)
        all_pct_err.extend(fold_pct)
        all_dir_hits.extend(fold_dir)
        all_bound_hits.extend(fold_bounds)

    total_n = len(all_abs_err)
    return {
        "fold_count": len(fold_metrics),
        "mae": round(sum(all_abs_err) / total_n, 4),
        "rmse": round(math.sqrt(sum(all_sq_err) / total_n), 4),
        "mape": round(sum(all_pct_err) / total_n, 4),
        "directional_accuracy": round((sum(all_dir_hits) / total_n) * 100.0, 2),
        "interval_coverage": round((sum(all_bound_hits) / total_n) * 100.0, 2),
        "fold_metrics": fold_metrics,
        "start_ts": timestamps[0].to_pydatetime().astimezone(UTC),
        "end_ts": timestamps[-1].to_pydatetime().astimezone(UTC),
        "last_model": last_model,
    }


async def execute_and_store_backtest(
    session: AsyncSession,
    asset: Asset,
    horizon: str,
    settings: Settings,
    strategy_type: str = "WALK_FORWARD_EXPANDING",
    n_folds: int = 4,
) -> MLModel:
    """Run walk-forward backtest and persist evaluation metrics in ml_models."""
    spec = get_horizon_spec(horizon, settings.intraday_horizon_hours)
    feature_df = await load_pit_feature_frame(session, asset, spec.timeframe, limit=1000)
    results = run_walk_forward_backtest_frame(
        feature_df,
        step_bars=spec.step_bars,
        strategy_type=strategy_type,
        n_folds=n_folds,
    )

    now_tag = datetime.now(UTC).strftime("%Y%m%d%H%M%S%f")
    model_version = f"backtest_{asset.symbol.lower()}_{spec.name.lower()}_{now_tag}"
    artifact_dir = Path(settings.model_artifact_dir)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = str(artifact_dir / f"{model_version}.joblib")
    joblib.dump(results["last_model"], artifact_path)

    model_record = MLModel(
        asset_id=asset.id,
        model_version=model_version,
        horizon=spec.name,
        algorithm=f"walk_forward_{strategy_type.lower()}",
        hyperparams={
            "strategy_type": strategy_type,
            "n_folds": n_folds,
            "step_bars": spec.step_bars,
            "feature_count": len(FEATURE_COLUMNS),
        },
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        train_start=results["start_ts"],  # type: ignore[arg-type]
        train_end=results["end_ts"],  # type: ignore[arg-type]
        metrics_summary={
            "fold_count": results["fold_count"],
            "mae": results["mae"],
            "rmse": results["rmse"],
            "mape": results["mape"],
            "directional_accuracy": results["directional_accuracy"],
            "interval_coverage": results["interval_coverage"],
            "fold_metrics": results["fold_metrics"],
        },
        artifact_path=artifact_path,
        is_active=False,
    )
    session.add(model_record)
    await session.commit()
    await session.refresh(model_record)
    return model_record


async def get_model_performance_report(session: AsyncSession | None) -> dict[str, object]:
    """Return active/historical ML models, walk-forward backtests, and live realized audit KPIs."""
    if session is None:
        return {
            "status": "not_connected",
            "message": "Database is not connected.",
            "live_accuracy": {
                "sample_count": 0,
                "mae": None,
                "rmse": None,
                "mape": None,
                "directional_accuracy": None,
                "interval_coverage": None,
            },
            "models": [],
        }

    live_summary = await compute_live_accuracy_summary(session, window_days=90)
    rows = (
        await session.execute(
            select(MLModel, Asset.symbol)
            .join(Asset, MLModel.asset_id == Asset.id)
            .order_by(MLModel.created_at.desc())
            .limit(40)
        )
    ).all()

    models = [
        {
            "id": m.id,
            "symbol": sym,
            "model_version": m.model_version,
            "horizon": m.horizon,
            "algorithm": m.algorithm,
            "feature_schema_version": m.feature_schema_version,
            "train_start": m.train_start,
            "train_end": m.train_end,
            "metrics_summary": m.metrics_summary,
            "is_active": m.is_active,
            "created_at": m.created_at,
        }
        for m, sym in rows
    ]
    status = "ok" if models else "no_data"
    message = (
        f"Loaded {len(models)} model evaluation records."
        if models
        else "No trained models or walk-forward backtests recorded yet."
    )
    return {
        "status": status,
        "message": message,
        "live_accuracy": live_summary,
        "models": models,
    }
