"""Multi-horizon forecasting models (Intraday, 1D, 7D, 30D) backed by ml_models."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from xgboost import XGBRegressor

from app.core.config import Settings
from app.db.models import Asset, MLModel
from app.features.pit_builder import FEATURE_COLUMNS, FEATURE_SCHEMA_VERSION, load_pit_feature_frame


@dataclass(frozen=True, slots=True)
class HorizonSpec:
    """Horizon mapping between forecast label, candle timeframe, and step shift."""

    name: str
    timeframe: str
    step_bars: int
    delta: timedelta


def get_horizon_spec(horizon: str, intraday_hours: int = 4) -> HorizonSpec:
    """Resolve timeframe, bar shift, and timedelta for a requested forecast horizon."""
    key = horizon.upper()
    mapping = {
        "INTRADAY": HorizonSpec("INTRADAY", "1h", intraday_hours, timedelta(hours=intraday_hours)),
        "1D": HorizonSpec("1D", "1d", 1, timedelta(days=1)),
        "7D": HorizonSpec("7D", "1d", 7, timedelta(days=7)),
        "30D": HorizonSpec("30D", "1d", 30, timedelta(days=30)),
    }
    if key not in mapping:
        raise ValueError(f"Unsupported forecast horizon: {horizon}")
    return mapping[key]


@dataclass(frozen=True, slots=True)
class ForecastOutput:
    """Generated point forecast, bounds, and serialized feature snapshot."""

    horizon: str
    model_id: uuid.UUID
    model_version: str
    prediction_created_at: datetime
    market_price_at_creation: Decimal
    price_currency: str
    price_unit: str
    target_at: datetime
    predicted_price: Decimal
    lower_bound: Decimal
    upper_bound: Decimal
    confidence_level: Decimal
    feature_snapshot: dict[str, object]
    as_of_timestamp: datetime


class HorizonRegressor:
    """Hybrid XGBoost / Ridge return forecaster with empirical conformal intervals."""

    def __init__(self, use_xgb: bool = True) -> None:
        self.use_xgb = use_xgb
        self.scaler = StandardScaler()
        self.point_model = (
            XGBRegressor(
                n_estimators=80,
                max_depth=3,
                learning_rate=0.05,
                subsample=0.85,
                colsample_bytree=0.85,
                random_state=42,
                objective="reg:squarederror",
            )
            if use_xgb
            else Ridge(alpha=2.0)
        )
        self.residual_q_low: float = -0.015
        self.residual_q_high: float = 0.015

    def fit(self, x_train: np.ndarray, y_train: np.ndarray) -> None:
        """Fit return regressor and calibrate 90% empirical residual quantiles."""
        x_scaled = self.scaler.fit_transform(x_train)
        self.point_model.fit(x_scaled, y_train)
        preds = self.point_model.predict(x_scaled)
        residuals = y_train - preds
        if len(residuals) >= 10:
            self.residual_q_low = float(np.quantile(residuals, 0.05))
            self.residual_q_high = float(np.quantile(residuals, 0.95))
            spread = max(abs(self.residual_q_low), abs(self.residual_q_high), 0.002)
            self.residual_q_low = min(self.residual_q_low, -spread * 0.5)
            self.residual_q_high = max(self.residual_q_high, spread * 0.5)

    def predict_return_with_bounds(self, x_row: np.ndarray) -> tuple[float, float, float]:
        """Predict forward return and calibrated 90% lower/upper return bounds."""
        x_scaled = self.scaler.transform(x_row)
        pred_ret = float(np.clip(self.point_model.predict(x_scaled)[0], -0.25, 0.25))
        low_ret = float(np.clip(pred_ret + self.residual_q_low, -0.35, 0.25))
        high_ret = float(np.clip(pred_ret + self.residual_q_high, -0.25, 0.35))
        if low_ret > pred_ret:
            low_ret = pred_ret - 0.005
        if high_ret < pred_ret:
            high_ret = pred_ret + 0.005
        return pred_ret, low_ret, high_ret


def prepare_supervised_dataset(
    feature_df: pd.DataFrame, step_bars: int
) -> tuple[pd.DataFrame, pd.Series]:
    """Create supervised X, y pairs predicting forward relative return over step_bars."""
    df = feature_df.copy()
    future_close = df["close"].shift(-step_bars)
    df["target_return"] = (future_close - df["close"]) / df["close"]
    labeled = df.dropna(subset=["target_return"]).reset_index(drop=True)
    return labeled[FEATURE_COLUMNS], labeled["target_return"]


async def train_and_forecast_horizon(
    session: AsyncSession,
    asset: Asset,
    horizon: str,
    settings: Settings,
) -> ForecastOutput:
    """Train model for (asset, horizon) and generate an auditable forecast."""
    spec = get_horizon_spec(horizon, settings.intraday_horizon_hours)
    feature_df = await load_pit_feature_frame(session, asset, spec.timeframe, limit=500)
    if len(feature_df) < spec.step_bars + 15:
        raise ValueError(
            f"Insufficient {spec.timeframe} prices for {asset.symbol} {spec.name} forecast "
            f"(have {len(feature_df)}, need >= {spec.step_bars + 15})."
        )

    x_df, y_series = prepare_supervised_dataset(feature_df, spec.step_bars)
    use_xgb = len(x_df) >= 35
    regressor = HorizonRegressor(use_xgb=use_xgb)
    regressor.fit(x_df.to_numpy(dtype=float), y_series.to_numpy(dtype=float))

    latest_row = feature_df.iloc[-1]
    latest_ts = latest_row["timestamp"].to_pydatetime().astimezone(UTC)
    now_utc = datetime.now(UTC)
    created_ts = max(now_utc, latest_ts)
    current_price = Decimal(str(round(float(latest_row["close"]), 6)))
    target_at = created_ts + spec.delta

    x_latest = feature_df[FEATURE_COLUMNS].iloc[[-1]].to_numpy(dtype=float)
    pred_ret, low_ret, high_ret = regressor.predict_return_with_bounds(x_latest)

    pred_price = (current_price * Decimal(str(1.0 + pred_ret))).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    low_price = min(
        pred_price,
        (current_price * Decimal(str(1.0 + low_ret))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        ),
    )
    high_price = max(
        pred_price,
        (current_price * Decimal(str(1.0 + high_ret))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        ),
    )

    algo_name = "xgboost_conformal" if use_xgb else "ridge_conformal"
    ts_tag = now_utc.strftime("%Y%m%d%H%M%S%f")
    model_version = f"{algo_name}_{asset.symbol.lower()}_{spec.name.lower()}_{ts_tag}"

    artifact_dir = Path(settings.model_artifact_dir)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = str(artifact_dir / f"{model_version}.joblib")
    joblib.dump(regressor, artifact_path)

    prior_models = list(
        await session.scalars(
            select(MLModel).where(
                MLModel.asset_id == asset.id,
                MLModel.horizon == spec.name,
                MLModel.is_active.is_(True),
            )
        )
    )
    for pm in prior_models:
        pm.is_active = False

    model_record = MLModel(
        asset_id=asset.id,
        model_version=model_version,
        horizon=spec.name,
        algorithm=algo_name,
        hyperparams={"step_bars": spec.step_bars, "timeframe": spec.timeframe},
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        train_start=feature_df.iloc[0]["timestamp"].to_pydatetime().astimezone(UTC),
        train_end=latest_ts,
        metrics_summary={"train_samples": int(len(x_df))},
        artifact_path=artifact_path,
        is_active=True,
    )
    session.add(model_record)
    await session.commit()
    await session.refresh(model_record)

    snapshot: dict[str, object] = {col: round(float(latest_row[col]), 6) for col in FEATURE_COLUMNS}
    snapshot["_meta"] = {
        "timeframe": spec.timeframe,
        "step_bars": spec.step_bars,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "predicted_return": round(pred_ret, 6),
        "price_timestamp": latest_ts.isoformat(),
    }

    return ForecastOutput(
        horizon=spec.name,
        model_id=model_record.id,
        model_version=model_version,
        prediction_created_at=created_ts,
        market_price_at_creation=current_price,
        price_currency=asset.currency,
        price_unit=asset.unit,
        target_at=target_at,
        predicted_price=pred_price,
        lower_bound=low_price,
        upper_bound=high_price,
        confidence_level=Decimal("0.9000"),
        feature_snapshot=snapshot,
        as_of_timestamp=latest_ts,
    )
