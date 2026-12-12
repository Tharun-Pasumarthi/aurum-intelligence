"""Integration tests for refined Aurum Intelligence FastAPI endpoints."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.db.models import (
    Asset,
    Base,
    DataSource,
    MarketPrice,
    MLModel,
    Prediction,
    PredictionResult,
    SourceFetchLog,
)
from app.db.seed import seed_reference_data
from app.db.session import get_db, reset_db_state
from app.main import create_app


@pytest.fixture()
async def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "api_test.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("DATABASE_SYNC_URL", f"sqlite:///{db_file.as_posix()}")
    for key_var in (
        "TWELVEDATA_API_KEY",
        "ALPHAVANTAGE_API_KEY",
        "KITE_API_KEY",
        "KITE_ACCESS_TOKEN",
        "FRED_API_KEY",
        "NEWS_API_KEY",
        "TELEGRAM_BOT_TOKEN",
    ):
        monkeypatch.delenv(key_var, raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    get_settings.cache_clear()
    reset_db_state()

    engine = create_async_engine(db_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        await seed_reference_data(session)

    app = create_app()

    async def override_get_db():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        yield client, factory

    await engine.dispose()
    reset_db_state()
    get_settings.cache_clear()


def test_health_swagger_cors_and_unconnected_states(api_client) -> None:
    client, _ = api_client

    health = client.get("/api/v1/health", headers={"Origin": "http://localhost:5173"})
    assert health.status_code == 200
    assert health.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "x-request-id" in health.headers
    assert health.json()["status"] == "ok"
    assert health.json()["db_ok"] is True

    docs = client.get("/docs")
    assert docs.status_code == 200
    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    for expected_path in (
        "/api/v1/health",
        "/api/v1/market/overview",
        "/api/v1/market/prices",
        "/api/v1/market/history",
        "/api/v1/predictions/latest",
        "/api/v1/sources/status",
    ):
        assert expected_path in paths

    # Sources & notification_channels separated cleanly
    sources = client.get("/api/v1/sources/status")
    assert sources.status_code == 200
    src_by_code = {s["code"]: s for s in sources.json()["sources"]}
    assert src_by_code["alphavantage"]["status"] == "not_connected"
    assert src_by_code["ibja"]["status"] == "not_connected"
    assert src_by_code["kite_mcx"]["status"] == "not_connected"
    assert src_by_code["frankfurter"]["status"] == "configured"
    ch_by_code = {c["code"]: c for c in sources.json()["notification_channels"]}
    assert ch_by_code["telegram"]["status"] == "not_connected"

    overview = client.get("/api/v1/market/overview")
    assert overview.status_code == 200
    ov_data = overview.json()
    assert ov_data["status"] == "not_connected"
    assert len(ov_data["assets"]) == 4
    assert all(a["latest_close"] is None for a in ov_data["assets"])

    assert client.get("/api/v1/market/history?symbol=INVALID_SYM").status_code == 404

    preds = client.get("/api/v1/predictions/latest")
    assert preds.status_code == 200
    assert preds.json()["status"] == "not_available"
    assert preds.json()["ml_engine_status"] == "not_implemented"


@pytest.mark.asyncio
async def test_timeframes_parity_separation_and_refined_audit_fields(
    api_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, factory = api_client
    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "test-only-av-key")
    get_settings.cache_clear()

    # Alpha Vantage only supports 1d/1w/1mo -> 1h returns unavailable (never fabricated!)
    intraday_hist = client.get("/api/v1/market/history?symbol=XAUUSD&timeframe=1h")
    assert intraday_hist.status_code == 200
    assert intraday_hist.json()["status"] == "unavailable"
    assert intraday_hist.json()["candles"] == []
    assert "1d" in intraday_hist.json()["supported_timeframes"]

    ts1 = datetime(2026, 12, 8, 21, 0, tzinfo=UTC)
    ts2 = datetime(2026, 12, 9, 21, 0, tzinfo=UTC)

    async with factory() as session:
        xau = await session.scalar(select(Asset).where(Asset.symbol == "XAUUSD"))
        src = await session.scalar(select(DataSource).where(DataSource.code == "alphavantage"))
        assert xau is not None and src is not None

        session.add_all(
            [
                MarketPrice(
                    asset_id=xau.id,
                    source_id=src.id,
                    timeframe="1d",
                    price_timestamp=ts1,
                    open_price=Decimal("2640.10"),
                    high_price=Decimal("2645.50"),
                    low_price=Decimal("2638.00"),
                    close_price=Decimal("2644.25"),
                    original_currency="USD",
                    original_unit="TROY_OZ",
                    usdinr_rate=Decimal("84.70"),
                    fx_observation_date=date(2026, 12, 8),
                    normalized_inr_price=Decimal("72000.50"),
                    normalization_basis="SPOT_INR_PARITY",
                    data_quality_flags={"is_stale": False, "fx_exact_date_match": True},
                ),
                MarketPrice(
                    asset_id=xau.id,
                    source_id=src.id,
                    timeframe="1d",
                    price_timestamp=ts2,
                    open_price=Decimal("2644.25"),
                    high_price=Decimal("2651.00"),
                    low_price=Decimal("2643.50"),
                    close_price=Decimal("2650.75"),
                    original_currency="USD",
                    original_unit="TROY_OZ",
                    usdinr_rate=Decimal("84.80"),
                    fx_observation_date=date(2026, 12, 9),
                    normalized_inr_price=Decimal("72262.70"),
                    normalization_basis="SPOT_INR_PARITY",
                    data_quality_flags={"is_stale": False, "fx_exact_date_match": True},
                ),
                SourceFetchLog(
                    source_id=src.id,
                    job_name="av_sync",
                    started_at=ts2,
                    finished_at=ts2 + timedelta(seconds=2),
                    status="SUCCESS",
                    records_fetched=2,
                    records_saved=2,
                    http_status=200,
                ),
            ]
        )

        model = MLModel(
            asset_id=xau.id,
            model_version="xgb_xauusd_1d_audit_v1",
            horizon="1D",
            algorithm="xgboost",
            feature_schema_version="v1",
            train_start=ts1 - timedelta(days=30),
            train_end=ts1,
            artifact_path="/tmp/m.joblib",
        )
        session.add(model)
        await session.flush()

        pred = Prediction(
            asset_id=xau.id,
            model_id=model.id,
            model_version=model.model_version,
            horizon="1D",
            prediction_created_at=ts2,
            market_price_at_creation=Decimal("2650.75"),
            price_currency="USD",
            price_unit="TROY_OZ",
            target_at=ts2 + timedelta(days=1),
            predicted_price=Decimal("2665.00"),
            lower_bound=Decimal("2640.00"),
            upper_bound=Decimal("2690.00"),
            feature_schema_version="v1.0",
            feature_snapshot={"ret_1d": 0.0024},
            status="RESOLVED",
        )
        session.add(pred)
        await session.flush()

        session.add(
            PredictionResult(
                prediction_id=pred.id,
                actual_price=Decimal("2662.50"),
                signed_error=Decimal("-2.50"),
                absolute_error=Decimal("2.50"),
                percentage_error=Decimal("0.0939"),
                direction_correct=True,
                within_bounds=True,
                actual_price_timestamp=ts2 + timedelta(days=1),
                resolution_source_id=src.id,
                resolution_status="RESOLVED",
                resolved_at=ts2 + timedelta(days=1, minutes=5),
            )
        )
        await session.commit()

    # Sources status does not leak API key
    src_resp = client.get("/api/v1/sources/status")
    assert src_resp.status_code == 200
    assert "test-only-av-key" not in json.dumps(src_resp.json())

    # Overview distinguishes calculated intl INR parity from actual MCX
    ov = client.get("/api/v1/market/overview?metal=GOLD")
    assert ov.status_code == 200
    assets_map = {a["symbol"]: a for a in ov.json()["assets"]}
    assert Decimal(str(assets_map["XAUUSD"]["calculated_intl_inr_parity"])) == Decimal("72262.7000")
    assert assets_map["XAUUSD"]["actual_india_market_inr"] is None
    assert assets_map["MCX_GOLD"]["status"] == "not_connected"
    assert assets_map["MCX_GOLD"]["actual_india_market_inr"] is None

    # Predictions latest returns full refined audit fields
    preds = client.get("/api/v1/predictions/latest?symbol=XAUUSD")
    assert preds.status_code == 200
    item = preds.json()["predictions"][0]
    for field in (
        "prediction_created_at",
        "market_price_at_creation",
        "target_at",
        "predicted_price",
        "lower_bound",
        "upper_bound",
        "model_version",
        "feature_snapshot",
        "actual_price",
        "signed_error",
        "absolute_error",
        "percentage_error",
        "actual_price_timestamp",
        "resolution_source_code",
        "resolution_status",
        "resolved_at",
    ):
        assert item[field] is not None


def test_health_degraded_when_database_url_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    get_settings.cache_clear()
    reset_db_state()
    app = create_app()
    with TestClient(app) as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "degraded"
        assert resp.json()["db_ok"] is False
    get_settings.cache_clear()
