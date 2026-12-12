"""Tests for prediction audit metrics, secret redaction, and unresolved prediction serialization."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.schemas import PredictionAuditItem
from app.core.redaction import redact_secrets, redact_text
from app.db.models import Asset, Base, MLModel, Prediction, PredictionResult
from app.services.prediction_audit import compute_prediction_errors
from app.services.predictions import get_latest_predictions


def test_compute_prediction_errors_positive_negative_and_zero_denominator() -> None:
    metrics_up = compute_prediction_errors(
        predicted_price=Decimal("2660.00"),
        actual_price=Decimal("2665.00"),
        market_price_at_creation=Decimal("2650.00"),
        lower_bound=Decimal("2640.00"),
        upper_bound=Decimal("2680.00"),
    )
    assert metrics_up.signed_error == Decimal("5.000000")
    assert metrics_up.absolute_error == Decimal("5.000000")
    assert metrics_up.percentage_error == Decimal("0.187617")
    assert metrics_up.direction_correct is True
    assert metrics_up.within_bounds is True

    metrics_miss = compute_prediction_errors(
        predicted_price=Decimal("2660.00"),
        actual_price=Decimal("2630.00"),
        market_price_at_creation=Decimal("2650.00"),
        lower_bound=Decimal("2640.00"),
        upper_bound=Decimal("2680.00"),
    )
    assert metrics_miss.signed_error == Decimal("-30.000000")
    assert metrics_miss.absolute_error == Decimal("30.000000")
    assert metrics_miss.direction_correct is False
    assert metrics_miss.within_bounds is False

    # Zero-denominator protection prevents ZeroDivisionError
    metrics_zero = compute_prediction_errors(
        predicted_price=Decimal("10.00"),
        actual_price=Decimal("0"),
        market_price_at_creation=Decimal("10.00"),
        lower_bound=Decimal("5.00"),
        upper_bound=Decimal("15.00"),
    )
    assert metrics_zero.signed_error == Decimal("-10.000000")
    assert metrics_zero.absolute_error == Decimal("10.000000")
    assert metrics_zero.percentage_error is None


def test_redact_secrets_and_text_scrubs_credentials() -> None:
    raw = {
        "apikey": "SUPER_SECRET_AV_KEY",
        "symbol": "GOLD",
        "nested": [
            {"token": "tok_123", "Authorization": "Bearer abc.def.ghi"},
            "https://api.telegram.org/bot9166690480:AAHMgSecretToken/sendMessage?apikey=xyz",
        ],
    }
    scrubbed = redact_secrets(raw)
    assert scrubbed["apikey"] == "[REDACTED]"
    assert scrubbed["symbol"] == "GOLD"
    assert scrubbed["nested"][0]["token"] == "[REDACTED]"
    assert scrubbed["nested"][0]["Authorization"] == "[REDACTED]"
    assert "AAHMgSecretToken" not in scrubbed["nested"][1]
    assert "xyz" not in scrubbed["nested"][1]

    err = redact_text(
        "GET https://www.alphavantage.co/query?function=GOLD_SILVER_SPOT&apikey=MYKEY"
    )
    assert "MYKEY" not in err
    assert "[REDACTED]" in err


@pytest.mark.asyncio
async def test_latest_predictions_handles_pending_unresolved_rows(tmp_path: Path) -> None:
    db_file = tmp_path / "pred_audit.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        asset = Asset(
            symbol="XAUUSD",
            name="Spot Gold",
            metal="GOLD",
            market="INTL",
            exchange="SPOT",
            currency="USD",
            unit="TROY_OZ",
        )
        session.add(asset)
        await session.flush()

        ts = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
        model = MLModel(
            asset_id=asset.id,
            model_version="xgb_xau_1d_audit_test",
            horizon="1D",
            algorithm="xgboost",
            feature_schema_version="v1.0",
            train_start=ts - timedelta(days=60),
            train_end=ts,
            artifact_path="/tmp/m.joblib",
        )
        session.add(model)
        await session.flush()

        pred = Prediction(
            asset_id=asset.id,
            model_id=model.id,
            model_version=model.model_version,
            horizon="1D",
            prediction_created_at=ts,
            market_price_at_creation=Decimal("2650.000000"),
            price_currency="USD",
            price_unit="TROY_OZ",
            target_at=ts + timedelta(days=1),
            predicted_price=Decimal("2665.000000"),
            lower_bound=Decimal("2640.000000"),
            upper_bound=Decimal("2690.000000"),
            feature_schema_version="v1.0",
            feature_snapshot_hash="f" * 64,
            feature_snapshot={"ret_1": 0.002},
            status="PENDING",
        )
        session.add(pred)
        await session.flush()

        res = PredictionResult(
            prediction_id=pred.id,
            resolution_status="PENDING",
        )
        session.add(res)
        await session.commit()

        payload = await get_latest_predictions(session, limit=10)
        assert payload["count"] == 1
        item = PredictionAuditItem.model_validate(payload["predictions"][0])
        assert item.resolution_status == "PENDING"
        assert item.actual_price is None
        assert item.direction_correct is None
        assert item.within_bounds is None
        assert item.resolved_at is None

    await engine.dispose()
