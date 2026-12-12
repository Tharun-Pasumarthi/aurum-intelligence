"""Integration tests for macro, news, ML forecasting/audit, backtest, and RLS-scoped APIs."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.audit.service import record_prediction_audit, resolve_due_predictions
from app.backtesting.engine import execute_and_store_backtest
from app.core.config import Settings, get_settings
from app.core.security import SupabaseAuthClaims, get_current_supabase_claims
from app.db.models import (
    Asset,
    Base,
    DataSource,
    MarketPrice,
    MLModel,
    PredictionResult,
    RawIngestionPayload,
    SourceFetchLog,
)
from app.db.seed import seed_reference_data
from app.db.session import get_db
from app.features.pit_builder import load_pit_feature_frame
from app.forecasting.engine import train_and_forecast_horizon
from app.macro.adapters import FREDMacroAdapter
from app.macro.service import sync_fred_macro_series
from app.main import create_app
from app.news.service import ingest_and_score_news


@pytest.fixture()
async def db_session(tmp_path: Path):
    db_file = tmp_path / "intel_e2e.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")

    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        await seed_reference_data(session)
        yield session

    await engine.dispose()


@pytest.mark.asyncio
async def test_fred_macro_sync_pit_leakage_and_news_ingestion(db_session: AsyncSession) -> None:
    def fred_handler(request: httpx.Request) -> httpx.Response:
        series_id = request.url.params.get("series_id")
        val = "4.25" if series_id == "DGS10" else ("4.05" if series_id == "DGS2" else "2.70")
        return httpx.Response(
            200,
            json={
                "observations": [
                    {"date": "2026-12-01", "value": val},
                    {"date": "2026-12-05", "value": "."},
                ]
            },
        )

    fred_client = httpx.AsyncClient(transport=httpx.MockTransport(fred_handler))
    adapter = FREDMacroAdapter(api_key="mock-fred-key", client=fred_client)
    settings = Settings(_env_file=None, fred_api_key="mock-fred-key", news_api_key="mock-news-key")

    macro_out = await sync_fred_macro_series(db_session, settings, adapter=adapter)
    assert macro_out["status"] == "ok"
    assert macro_out["saved"] == 5

    # Verify conservative raw provenance & secret redaction
    raw_rows = list(await db_session.scalars(select(RawIngestionPayload)))
    assert len(raw_rows) >= 1
    assert all(r.storage_policy == "HASH_AND_SUMMARY" for r in raw_rows)
    assert all("mock-fred-key" not in json.dumps(r.request_params) for r in raw_rows)

    def news_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "ok",
                "articles": [
                    {
                        "title": "Gold rallies as Treasury yields stabilize ahead of FOMC",
                        "url": "https://reuters.com/markets/gold-fomc-2026",
                        "description": "Strong safe-haven bullion demand supports gold and silver.",
                        "publishedAt": "2026-12-08T14:00:00Z",
                    }
                ],
            },
        )

    news_client = httpx.AsyncClient(transport=httpx.MockTransport(news_handler))
    news_out = await ingest_and_score_news(db_session, settings, newsapi_client=news_client)
    assert news_out["saved"] == 1

    # Add daily gold prices across 2026-11-30 and 2026-12-08 and test strict PIT leakage check
    src = await db_session.scalar(select(DataSource).where(DataSource.code == "alphavantage"))
    asset = await db_session.scalar(select(Asset).where(Asset.symbol == "XAUUSD"))
    assert src is not None and asset is not None

    for day, price in [(datetime(2026, 11, 29, 21, 0, tzinfo=UTC), "2610.00")]:
        db_session.add(
            MarketPrice(
                asset_id=asset.id,
                source_id=src.id,
                timeframe="1d",
                price_timestamp=day,
                open_price=Decimal(price),
                high_price=Decimal(price),
                low_price=Decimal(price),
                close_price=Decimal(price),
                original_currency="USD",
                original_unit="TROY_OZ",
            )
        )
    await db_session.commit()

    # Query PIT frame as_of Nov 30 -> Dec 01 FRED release must NOT leak into Nov frame!
    pit_nov = await load_pit_feature_frame(
        db_session, asset, "1d", as_of=datetime(2026, 11, 30, 0, 0, tzinfo=UTC)
    )
    assert float(pit_nov.iloc[-1]["us_10y_yield"]) == 0.0
    assert float(pit_nov.iloc[-1]["news_count_24h"]) == 0.0

    # Inject an HTTP failure in FRED -> verify redacted error log
    err_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(500, text="Bad response apikey=mock-fred-key")
        )
    )
    err_adapter = FREDMacroAdapter(api_key="mock-fred-key", client=err_client)
    await sync_fred_macro_series(db_session, settings, adapter=err_adapter)
    failed_logs = list(
        await db_session.scalars(select(SourceFetchLog).where(SourceFetchLog.status == "FAILED"))
    )
    assert len(failed_logs) >= 1
    assert all("mock-fred-key" not in (log.error_message or "") for log in failed_logs)

    await fred_client.aclose()
    await news_client.aclose()
    await err_client.aclose()


@pytest.mark.asyncio
async def test_forecast_audit_resolution_and_walk_forward_backtest(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    src = await db_session.scalar(select(DataSource).where(DataSource.code == "alphavantage"))
    asset = await db_session.scalar(select(Asset).where(Asset.symbol == "XAUUSD"))
    assert src is not None and asset is not None

    base_ts = datetime(2026, 9, 1, 21, 0, tzinfo=UTC)
    for idx in range(50):
        px = Decimal("2600.00") + Decimal(idx * 2)
        db_session.add(
            MarketPrice(
                asset_id=asset.id,
                source_id=src.id,
                timeframe="1d",
                price_timestamp=base_ts + timedelta(days=idx),
                open_price=px - Decimal("3.00"),
                high_price=px + Decimal("5.00"),
                low_price=px - Decimal("4.00"),
                close_price=px,
                original_currency="USD",
                original_unit="TROY_OZ",
            )
        )
    await db_session.commit()

    settings = Settings(_env_file=None, model_artifact_dir=str(tmp_path / "models"))
    fc = await train_and_forecast_horizon(db_session, asset, "1D", settings)
    pred = await record_prediction_audit(db_session, asset, fc)
    assert pred.status == "PENDING"

    bt_model = await execute_and_store_backtest(db_session, asset, "1D", settings)
    assert isinstance(bt_model, MLModel)
    assert bt_model.metrics_summary["fold_count"] >= 1

    # Add a future market price matching target_at and resolve without mutating Prediction
    db_session.add(
        MarketPrice(
            asset_id=asset.id,
            source_id=src.id,
            timeframe="1d",
            price_timestamp=pred.target_at,
            open_price=Decimal("2700.00"),
            high_price=Decimal("2710.00"),
            low_price=Decimal("2695.00"),
            close_price=Decimal("2705.00"),
            original_currency="USD",
            original_unit="TROY_OZ",
        )
    )
    await db_session.commit()

    resolved_cnt = await resolve_due_predictions(
        db_session, now=pred.target_at + timedelta(hours=1)
    )
    assert resolved_cnt == 1

    res = await db_session.scalar(
        select(PredictionResult).where(PredictionResult.prediction_id == pred.id)
    )
    assert res is not None
    assert res.resolution_status == "RESOLVED"
    assert res.actual_price == Decimal("2705.000000")
    assert res.resolution_source_id == src.id


@pytest.mark.asyncio
async def test_api_endpoints_and_user_isolation(db_session: AsyncSession) -> None:
    app = create_app()
    user_a = uuid.uuid4()
    user_b = uuid.uuid4()
    active_uid = [user_a]

    async def override_db():
        yield db_session

    async def override_claims() -> SupabaseAuthClaims:
        return SupabaseAuthClaims(
            supabase_user_id=active_uid[0],
            email=f"{active_uid[0]}@aurum.local",
            role="ANALYST",
            full_name=None,
        )

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, database_url="sqlite+aiosqlite:///:memory:"
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Public macro / news / models endpoints
        macro_res = await client.get("/api/v1/macro")
        assert macro_res.status_code == 200
        assert len(macro_res.json()["series"]) >= 8

        news_res = await client.get("/api/v1/news")
        assert news_res.status_code == 200
        assert news_res.json()["status"] == "not_connected"

        perf_res = await client.get("/api/v1/models/performance")
        assert perf_res.status_code == 200

        # Unauthenticated request to user-owned alerts MUST return 401
        unauth = await client.get("/api/v1/alerts/rules")
        assert unauth.status_code == 401

        # Authenticated User A creates alert rule and Telegram subscription
        app.dependency_overrides[get_current_supabase_claims] = override_claims
        create_rule = await client.post(
            "/api/v1/alerts/rules",
            json={
                "name": "Gold Breakout",
                "symbol": "XAUUSD",
                "rule_type": "PRICE_THRESHOLD",
                "condition_config": {"symbol": "XAUUSD", "operator": "gte", "threshold": 2700},
            },
        )
        assert create_rule.status_code == 201
        rule_id = create_rule.json()["id"]

        sub_res = await client.post("/api/v1/alerts/telegram", json={"chat_id": "111222333"})
        assert sub_res.status_code == 201

        # Switch identity to User B -> MUST see 0 rules, 0 chats, and 404 deleting User A's rule
        active_uid[0] = user_b
        rules_b = await client.get("/api/v1/alerts/rules")
        assert rules_b.status_code == 200
        assert rules_b.json()["count"] == 0

        subs_b = await client.get("/api/v1/alerts/telegram")
        assert subs_b.status_code == 200
        assert subs_b.json()["count"] == 0

        del_b = await client.delete(f"/api/v1/alerts/rules/{rule_id}")
        assert del_b.status_code == 404

    app.dependency_overrides.clear()
