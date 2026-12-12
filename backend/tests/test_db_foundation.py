"""Database foundation & refinement tests for the Aurum Intelligence PostgreSQL schema."""

import io
import uuid
from contextlib import redirect_stdout
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from alembic import command
from app.core.config import Settings, get_settings
from app.db.models import (
    AlertDelivery,
    Asset,
    Base,
    DataSource,
    EconomicEventOccurrence,
    EconomicObservation,
    EconomicSeries,
    MarketIndicator,
    MarketPrice,
    MLModel,
    NewsArticle,
    NewsAssetLink,
    NotificationChannel,
    Prediction,
    PredictionResult,
    RawIngestionPayload,
    SourceFetchLog,
    TelegramSubscription,
    User,
    UserAlertRule,
)

EXPECTED_TABLES = {
    "assets",
    "data_sources",
    "notification_channels",
    "source_fetch_logs",
    "raw_ingestion_payloads",
    "market_prices",
    "economic_series",
    "economic_event_occurrences",
    "economic_observations",
    "news_articles",
    "news_asset_links",
    "market_indicators",
    "ml_models",
    "predictions",
    "prediction_results",
    "users",
    "user_alert_rules",
    "telegram_subscriptions",
    "alert_deliveries",
}


@pytest.fixture()
async def db_session(tmp_path: Path):
    db_file = tmp_path / "db_foundation.db"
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
        yield session

    await engine.dispose()


def test_metadata_contains_all_refined_tables() -> None:
    assert set(Base.metadata.tables.keys()) == EXPECTED_TABLES


def test_database_credentials_require_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_SYNC_URL", raising=False)
    settings = Settings(_env_file=None)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        settings.require_database_url()
    with pytest.raises(RuntimeError, match="DATABASE_SYNC_URL"):
        settings.require_database_sync_url()


def test_alembic_0001_and_0002_are_reversible_in_offline_postgresql_sql_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_SYNC_URL", "postgresql+psycopg://user:pass@localhost:5432/aurum")
    get_settings.cache_clear()
    try:
        alembic_ini = Path(__file__).resolve().parents[1] / "alembic.ini"
        up_buf = io.StringIO()
        with redirect_stdout(up_buf):
            command.upgrade(Config(str(alembic_ini)), "head", sql=True)
        up_sql = up_buf.getvalue()

        assert "CREATE TABLE raw_ingestion_payloads" in up_sql
        assert "CREATE TABLE economic_event_occurrences" in up_sql
        assert "CREATE TABLE notification_channels" in up_sql
        assert "ENABLE ROW LEVEL SECURITY" in up_sql
        assert "HASH_AND_SUMMARY" in up_sql
        assert "prevent_prediction_mutation" in up_sql
        assert "trg_predictions_immutable" in up_sql
        assert "ck_pred_results_consistency" in up_sql
        assert "FOR SELECT TO anon, authenticated USING (true)" in up_sql
        assert "FOR ALL TO anon, authenticated USING (false) WITH CHECK (false)" in up_sql
        assert "alert_deliveries_owner_select" in up_sql

        down_buf = io.StringIO()
        with redirect_stdout(down_buf):
            command.downgrade(Config(str(alembic_ini)), "head:base", sql=True)
        down_sql = down_buf.getvalue()
        assert "DISABLE ROW LEVEL SECURITY" in down_sql
        assert "DROP TABLE raw_ingestion_payloads" in down_sql
        assert "DROP TABLE assets" in down_sql
    finally:
        get_settings.cache_clear()


def test_naive_datetime_rejected_and_offset_normalized_to_utc() -> None:
    with pytest.raises(ValueError, match="timezone-aware UTC"):
        MarketPrice(
            asset_id=uuid.uuid4(),
            source_id=uuid.uuid4(),
            timeframe="1d",
            price_timestamp=datetime(2026, 12, 9, 10, 0),
            open_price=Decimal("2650.123456"),
            high_price=Decimal("2655.123456"),
            low_price=Decimal("2648.123456"),
            close_price=Decimal("2652.654321"),
            original_currency="USD",
            original_unit="TROY_OZ",
        )

    ist = timezone(timedelta(hours=5, minutes=30))
    mp = MarketPrice(
        asset_id=uuid.uuid4(),
        source_id=uuid.uuid4(),
        timeframe="1d",
        price_timestamp=datetime(2026, 12, 9, 15, 30, tzinfo=ist),
        open_price=Decimal("76850.50"),
        high_price=Decimal("76900.50"),
        low_price=Decimal("76800.50"),
        close_price=Decimal("76880.25"),
        original_currency="inr",
        original_unit="10G",
    )
    assert mp.price_timestamp.tzinfo == UTC
    assert mp.price_timestamp.hour == 10
    assert mp.original_currency == "INR"


@pytest.mark.asyncio
async def test_refined_schema_provenance_recurring_events_and_audit_fields(
    db_session: AsyncSession,
) -> None:
    asset = Asset(
        symbol="XAUUSD",
        name="Spot Gold",
        metal="GOLD",
        market="INTL",
        exchange="SPOT",
        currency="USD",
        unit="TROY_OZ",
    )
    src = DataSource(
        code="alphavantage",
        name="Alpha Vantage",
        source_category="MARKET",
        domain="alphavantage.co",
        trust_tier=2,
        supported_timeframes=["1d", "1w", "1mo"],
    )
    channel = NotificationChannel(
        code="telegram",
        name="Telegram Bot",
        channel_type="TELEGRAM",
    )
    user = User(
        supabase_user_id=uuid.uuid4(),
        email="analyst@aurum.local",
        full_name="Lead Analyst",
        role="ANALYST",
    )
    db_session.add_all([asset, src, channel, user])
    await db_session.flush()

    ts = datetime(2026, 12, 9, 21, 0, tzinfo=UTC)
    fetch_log = SourceFetchLog(
        source_id=src.id,
        job_name="av_sync",
        started_at=ts,
        finished_at=ts + timedelta(seconds=2),
        status="SUCCESS",
        records_fetched=1,
        records_saved=1,
        http_status=200,
    )
    db_session.add(fetch_log)
    await db_session.flush()

    raw_payload = RawIngestionPayload(
        source_id=src.id,
        fetch_log_id=fetch_log.id,
        request_type="GOLD_SILVER_HISTORY",
        request_params={"symbol": "GOLD", "interval": "daily"},
        retrieved_at=ts,
        payload_hash="b" * 64,
        response_status=200,
        storage_policy="FULL_APPROVED",
        raw_payload={"data": [{"date": "2026-12-09", "price": "2645.987654"}]},
    )
    db_session.add(raw_payload)
    await db_session.flush()

    mp = MarketPrice(
        asset_id=asset.id,
        source_id=src.id,
        raw_payload_id=raw_payload.id,
        timeframe="1d",
        price_timestamp=ts,
        open_price=Decimal("2640.123456"),
        high_price=Decimal("2648.654321"),
        low_price=Decimal("2639.000001"),
        close_price=Decimal("2645.987654"),
        original_currency="USD",
        original_unit="TROY_OZ",
        normalization_basis="SPOT_INR_PARITY",
        fx_observation_date=date(2026, 12, 9),
        data_quality_flags={"is_stale": False, "fx_exact_date_match": True},
    )
    db_session.add(mp)

    # Recurring economic events on a single EconomicSeries
    series = EconomicSeries(
        source_id=src.id,
        series_code="US_CPI_YOY",
        title="US CPI YoY",
        region="US",
        category="INFLATION",
        frequency="MONTHLY",
        unit="PCT",
    )
    db_session.add(series)
    await db_session.flush()

    occ_nov = EconomicEventOccurrence(
        series_id=series.id,
        occurrence_code="US_CPI_YOY:2026-11",
        title="US CPI Nov 2026 Release",
        impact_level="HIGH",
        scheduled_at=ts - timedelta(days=30),
        released_at=ts - timedelta(days=30),
        status="RELEASED",
    )
    occ_dec = EconomicEventOccurrence(
        series_id=series.id,
        occurrence_code="US_CPI_YOY:2026-12",
        title="US CPI Dec 2026 Release",
        impact_level="HIGH",
        scheduled_at=ts + timedelta(days=5),
        status="SCHEDULED",
    )
    db_session.add_all([occ_nov, occ_dec])
    await db_session.flush()

    obs = EconomicObservation(
        series_id=series.id,
        occurrence_id=occ_nov.id,
        raw_payload_id=raw_payload.id,
        observation_date=date(2026, 10, 31),
        released_at=ts - timedelta(days=30),
        vintage_date=date(2026, 11, 13),
        value=Decimal("2.700000"),
        unit="PCT",
    )
    article = NewsArticle(
        source_id=src.id,
        raw_payload_id=raw_payload.id,
        title="Fed holds steady ahead of CPI release",
        url="https://alphavantage.co/news/fed-cpi",
        canonical_hash="a" * 64,
        published_at=ts,
        verification_status="VERIFIED",
        corroboration_count=2,
        macro_tags=["FED", "CPI"],
    )
    db_session.add_all([obs, article])
    await db_session.flush()

    link = NewsAssetLink(article_id=article.id, asset_id=asset.id)
    indicator = MarketIndicator(
        asset_id=asset.id,
        timeframe="1d",
        indicator_timestamp=ts,
        indicator_name="CALCULATED_INTL_INR_PARITY",
        indicator_value=Decimal("72000.000000"),
        currency="INR",
        unit="10G",
    )
    model = MLModel(
        asset_id=asset.id,
        model_version="xgb_xauusd_1d_v1",
        horizon="1D",
        algorithm="xgboost_conformal",
        feature_schema_version="v1.0",
        train_start=ts - timedelta(days=90),
        train_end=ts,
        artifact_path="/tmp/model.joblib",
    )
    db_session.add_all([link, indicator, model])
    await db_session.flush()

    pred = Prediction(
        asset_id=asset.id,
        model_id=model.id,
        model_version=model.model_version,
        horizon="1D",
        prediction_created_at=ts,
        market_price_at_creation=Decimal("2645.987654"),
        price_currency="USD",
        price_unit="TROY_OZ",
        target_at=ts + timedelta(days=1),
        predicted_price=Decimal("2660.000000"),
        lower_bound=Decimal("2630.000000"),
        upper_bound=Decimal("2690.000000"),
        feature_schema_version="v1.0",
        feature_snapshot_hash="c" * 64,
        feature_snapshot={"ret_1": 0.002},
        status="RESOLVED",
    )
    db_session.add(pred)
    await db_session.flush()

    pr = PredictionResult(
        prediction_id=pred.id,
        actual_price=Decimal("2658.250000"),
        signed_error=Decimal("-1.750000"),
        absolute_error=Decimal("1.750000"),
        percentage_error=Decimal("0.065833"),
        direction_correct=True,
        within_bounds=True,
        actual_price_timestamp=ts + timedelta(days=1),
        resolution_source_id=src.id,
        resolution_status="RESOLVED",
        resolved_at=ts + timedelta(days=1, minutes=5),
    )
    rule = UserAlertRule(
        user_id=user.id,
        asset_id=asset.id,
        name="Gold > 2700",
        rule_type="PRICE_THRESHOLD",
        condition_config={"symbol": "XAUUSD", "operator": "gte", "threshold": 2700},
    )
    tg = TelegramSubscription(user_id=user.id, chat_id="123456789", is_verified=True)
    db_session.add_all([pr, rule, tg])
    await db_session.flush()

    deliv = AlertDelivery(
        rule_id=rule.id,
        channel_id=channel.id,
        subscription_id=tg.id,
        status="SENT",
        message_preview="Gold crossed 2700",
    )
    db_session.add(deliv)
    await db_session.commit()

    saved_res = await db_session.scalar(
        select(PredictionResult).where(PredictionResult.prediction_id == pred.id)
    )
    assert saved_res is not None
    assert saved_res.signed_error == Decimal("-1.750000")
    assert saved_res.absolute_error == Decimal("1.750000")
    assert saved_res.resolution_source_id == src.id
    assert saved_res.resolution_status == "RESOLVED"


@pytest.mark.asyncio
async def test_data_source_rejects_alerts_category(db_session: AsyncSession) -> None:
    bad_src = DataSource(
        code="bad_tg",
        name="Bad Category",
        source_category="ALERTS",
    )
    db_session.add(bad_src)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_unresolved_prediction_result_and_consistency_check(
    db_session: AsyncSession,
) -> None:
    asset = Asset(
        symbol="XAUUSD",
        name="Spot Gold",
        metal="GOLD",
        market="INTL",
        exchange="SPOT",
        currency="USD",
        unit="TROY_OZ",
    )
    src = DataSource(
        code="alphavantage",
        name="Alpha Vantage",
        source_category="MARKET",
        domain="alphavantage.co",
        trust_tier=2,
        supported_timeframes=["1d"],
    )
    db_session.add_all([asset, src])
    await db_session.flush()

    ts = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    model = MLModel(
        asset_id=asset.id,
        model_version="xgb_xau_pending_v1",
        horizon="1D",
        algorithm="xgboost",
        feature_schema_version="v1.0",
        train_start=ts - timedelta(days=30),
        train_end=ts,
        artifact_path="/tmp/m.joblib",
    )
    db_session.add(model)
    await db_session.flush()

    def make_pred(offset_hours: int) -> Prediction:
        p = Prediction(
            asset_id=asset.id,
            model_id=model.id,
            model_version=model.model_version,
            horizon="1D",
            prediction_created_at=ts + timedelta(hours=offset_hours),
            market_price_at_creation=Decimal("2650.000000"),
            price_currency="USD",
            price_unit="TROY_OZ",
            target_at=ts + timedelta(days=1, hours=offset_hours),
            predicted_price=Decimal("2665.000000"),
            lower_bound=Decimal("2640.000000"),
            upper_bound=Decimal("2690.000000"),
            feature_schema_version="v1.0",
            feature_snapshot_hash="d" * 64,
            feature_snapshot={"ret_1": 0.001},
            status="PENDING",
        )
        db_session.add(p)
        return p

    p_pending = make_pred(0)
    p_expired = make_pred(1)
    p_bad = make_pred(2)
    await db_session.flush()

    res_pending = PredictionResult(
        prediction_id=p_pending.id,
        resolution_status="PENDING",
    )
    res_expired = PredictionResult(
        prediction_id=p_expired.id,
        resolution_status="EXPIRED_NO_DATA",
    )
    db_session.add_all([res_pending, res_expired])
    await db_session.commit()

    assert res_pending.actual_price is None
    assert res_pending.resolved_at is None
    assert res_expired.actual_price is None

    # RESOLVED cannot leave actual/resolution columns NULL
    bad_resolved = PredictionResult(
        prediction_id=p_bad.id,
        resolution_status="RESOLVED",
        actual_price=None,
    )
    db_session.add(bad_resolved)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_prediction_record_is_immutable_after_creation(
    db_session: AsyncSession,
) -> None:
    asset = Asset(
        symbol="XAGUSD",
        name="Spot Silver",
        metal="SILVER",
        market="INTL",
        exchange="SPOT",
        currency="USD",
        unit="TROY_OZ",
    )
    db_session.add(asset)
    await db_session.flush()

    ts = datetime(2026, 12, 9, 14, 0, tzinfo=UTC)
    model = MLModel(
        asset_id=asset.id,
        model_version="xgb_xag_imm_v1",
        horizon="1D",
        algorithm="xgboost",
        feature_schema_version="v1.0",
        train_start=ts - timedelta(days=30),
        train_end=ts,
        artifact_path="/tmp/m_silver.joblib",
    )
    db_session.add(model)
    await db_session.flush()

    pred = Prediction(
        asset_id=asset.id,
        model_id=model.id,
        model_version=model.model_version,
        horizon="1D",
        prediction_created_at=ts,
        market_price_at_creation=Decimal("31.500000"),
        price_currency="USD",
        price_unit="TROY_OZ",
        target_at=ts + timedelta(days=1),
        predicted_price=Decimal("32.000000"),
        lower_bound=Decimal("30.800000"),
        upper_bound=Decimal("33.200000"),
        feature_schema_version="v1.0",
        feature_snapshot_hash="e" * 64,
        feature_snapshot={"ret_1": 0.004},
        status="PENDING",
    )
    db_session.add(pred)
    await db_session.commit()
    pred_id = pred.id

    pred.predicted_price = Decimal("35.000000")
    with pytest.raises(ValueError, match="immutable"):
        await db_session.flush()
    await db_session.rollback()

    reloaded = await db_session.scalar(select(Prediction).where(Prediction.id == pred_id))
    assert reloaded is not None
    assert reloaded.predicted_price == Decimal("32.000000")
