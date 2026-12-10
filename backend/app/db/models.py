"""SQLAlchemy 2.0 database foundation models for Aurum Intelligence."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, validates

JSONVariant = JSON().with_variant(JSONB(), "postgresql")
BigIntPK = BigInteger().with_variant(Integer(), "sqlite")


class UTCDatetime(TypeDecorator[datetime]):
    """Timezone-aware UTC DateTime preserving UTC across PostgreSQL and SQLite drivers."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, _dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime column requires a timezone-aware UTC datetime.")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, _dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


def utcnow() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(UTC)


def ensure_utc_datetime(value: datetime | None, field_name: str) -> datetime | None:
    """Validate that datetimes are timezone-aware and normalized to UTC."""
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be a timezone-aware UTC datetime.")
    return value.astimezone(UTC)


def ensure_decimal(value: Decimal | int | float | str | None, _field_name: str) -> Decimal | None:
    """Coerce numeric inputs cleanly into Decimal without float drift where possible."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


class Base(DeclarativeBase):
    """Declarative base for all Aurum Intelligence ORM models."""


class Asset(Base):
    """Tracked bullion assets preserving native market currency and unit."""

    __tablename__ = "assets"
    __table_args__ = (
        CheckConstraint("metal IN ('GOLD', 'SILVER')", name="ck_assets_metal"),
        CheckConstraint("market IN ('INTL', 'INDIA')", name="ck_assets_market"),
        CheckConstraint("length(currency) = 3", name="ck_assets_currency_len"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    symbol: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    metal: Mapped[str] = mapped_column(String(16), nullable=False)
    market: Mapped[str] = mapped_column(String(16), nullable=False)
    exchange: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    unit: Mapped[str] = mapped_column(String(16), nullable=False)
    purity: Mapped[str] = mapped_column(String(16), nullable=False, default="999")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    @validates("currency")
    def _validate_currency(self, _key: str, value: str) -> str:
        clean = value.strip().upper()
        if len(clean) != 3 or not clean.isalpha():
            raise ValueError(f"Invalid ISO currency code: {value}")
        return clean

    @validates("created_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res


class DataSource(Base):
    """Registered ingestion providers (MARKET, MACRO, NEWS, FX)."""

    __tablename__ = "data_sources"
    __table_args__ = (
        CheckConstraint(
            "source_category IN ('MARKET', 'MACRO', 'NEWS', 'FX')",
            name="ck_data_sources_category",
        ),
        CheckConstraint("trust_tier BETWEEN 1 AND 3", name="ck_data_sources_trust_tier"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    source_category: Mapped[str] = mapped_column(String(24), nullable=False)
    domain: Mapped[str | None] = mapped_column(String(128), nullable=True)
    base_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    trust_tier: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    supported_timeframes: Mapped[list[str]] = mapped_column(
        JSONVariant, nullable=False, default=list
    )
    metadata_json: Mapped[dict[str, object]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    @validates("created_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res


class NotificationChannel(Base):
    """Outbound notification delivery channels (separate from ingestion data_sources)."""

    __tablename__ = "notification_channels"
    __table_args__ = (
        CheckConstraint(
            "channel_type IN ('TELEGRAM', 'EMAIL', 'WEBHOOK')",
            name="ck_notification_channels_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    channel_type: Mapped[str] = mapped_column(String(24), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    metadata_json: Mapped[dict[str, object]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    @validates("created_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res


class SourceFetchLog(Base):
    """Operational telemetry for data source ingestion jobs."""

    __tablename__ = "source_fetch_logs"
    __table_args__ = (
        Index("ix_fetch_logs_job_started", "job_name", "started_at"),
        CheckConstraint("status IN ('RUNNING', 'SUCCESS', 'FAILED')", name="ck_fetch_logs_status"),
        CheckConstraint("records_fetched >= 0 AND records_saved >= 0", name="ck_fetch_logs_counts"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )
    job_name: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[datetime] = mapped_column(UTCDatetime(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDatetime(), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    records_fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_saved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    source: Mapped[DataSource | None] = relationship()

    @validates("started_at", "finished_at")
    def _validate_ts(self, key: str, value: datetime | None) -> datetime | None:
        return ensure_utc_datetime(value, key)


class RawIngestionPayload(Base):
    """Raw upstream response provenance obeying provider retention and licensing rules."""

    __tablename__ = "raw_ingestion_payloads"
    __table_args__ = (
        Index("ix_raw_payloads_source_retrieved", "source_id", "retrieved_at"),
        Index("ix_raw_payloads_hash", "payload_hash"),
        CheckConstraint(
            "storage_policy IN ('FULL_APPROVED', 'HASH_AND_SUMMARY', 'METADATA_ONLY')",
            name="ck_raw_payloads_policy",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("data_sources.id", ondelete="RESTRICT"), nullable=False
    )
    fetch_log_id: Mapped[int | None] = mapped_column(
        ForeignKey("source_fetch_logs.id", ondelete="SET NULL"), nullable=True
    )
    request_type: Mapped[str] = mapped_column(String(64), nullable=False)
    request_params: Mapped[dict[str, object]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    retrieved_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_policy: Mapped[str] = mapped_column(
        String(24), nullable=False, default="HASH_AND_SUMMARY"
    )
    payload_summary: Mapped[dict[str, object]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    raw_payload: Mapped[dict[str, object] | list[object] | None] = mapped_column(
        JSONVariant, nullable=True
    )
    retention_expires_at: Mapped[datetime | None] = mapped_column(UTCDatetime(), nullable=True)

    source: Mapped[DataSource] = relationship()
    fetch_log: Mapped[SourceFetchLog | None] = relationship()

    @validates("retrieved_at", "retention_expires_at")
    def _validate_ts(self, key: str, value: datetime | None) -> datetime | None:
        return ensure_utc_datetime(value, key)


class MarketPrice(Base):
    """OHLCV market price series preserving original currency/unit, FX alignment & quality."""

    __tablename__ = "market_prices"
    __table_args__ = (
        UniqueConstraint(
            "asset_id", "source_id", "timeframe", "price_timestamp", name="uq_mp_asset_src_tf_ts"
        ),
        Index("ix_mp_asset_tf_ts", "asset_id", "timeframe", "price_timestamp"),
        CheckConstraint(
            "open_price > 0 AND high_price > 0 AND low_price > 0 AND close_price > 0",
            name="ck_mp_positive_ohlc",
        ),
        CheckConstraint("high_price >= low_price", name="ck_mp_high_ge_low"),
        CheckConstraint("length(original_currency) = 3", name="ck_mp_currency_len"),
        CheckConstraint(
            "normalization_basis IN "
            "('NONE', 'SPOT_INR_PARITY', 'LANDED_INR_PARITY', 'EXCHANGE_ACTUAL')",
            name="ck_mp_norm_basis",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"), nullable=False
    )
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("data_sources.id", ondelete="RESTRICT"), nullable=False
    )
    raw_payload_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("raw_ingestion_payloads.id", ondelete="SET NULL"), nullable=True
    )
    timeframe: Mapped[str] = mapped_column(String(16), nullable=False)
    price_timestamp: Mapped[datetime] = mapped_column(UTCDatetime(), nullable=False)
    open_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    high_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    low_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    close_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), nullable=True)
    open_interest: Mapped[Decimal | None] = mapped_column(Numeric(20, 4), nullable=True)
    original_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    original_unit: Mapped[str] = mapped_column(String(16), nullable=False)
    usdinr_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    fx_observation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    normalized_inr_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    landed_parity_inr: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    premium_discount_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    normalization_basis: Mapped[str] = mapped_column(String(32), nullable=False, default="NONE")
    data_quality_flags: Mapped[dict[str, object]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    ingested_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    asset: Mapped[Asset] = relationship()
    source: Mapped[DataSource] = relationship()
    raw_payload: Mapped[RawIngestionPayload | None] = relationship()

    @validates("price_timestamp", "ingested_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res

    @validates("original_currency")
    def _validate_currency(self, _key: str, value: str) -> str:
        clean = value.strip().upper()
        if len(clean) != 3 or not clean.isalpha():
            raise ValueError(f"Invalid ISO currency code: {value}")
        return clean

    @validates("open_price", "high_price", "low_price", "close_price")
    def _validate_positive_prices(self, key: str, value: Decimal | int | float | str) -> Decimal:
        dec = ensure_decimal(value, key)
        assert dec is not None
        if dec <= 0:
            raise ValueError(f"{key} must be strictly positive, got {dec}")
        return dec


class EconomicSeries(Base):
    """Macroeconomic indicator / FX series metadata."""

    __tablename__ = "economic_series"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("data_sources.id", ondelete="RESTRICT"), nullable=False
    )
    series_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    region: Mapped[str] = mapped_column(String(16), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    frequency: Mapped[str] = mapped_column(String(16), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    source: Mapped[DataSource] = relationship()

    @validates("created_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res


class EconomicEventOccurrence(Base):
    """Individual scheduled or released occurrences of a recurring economic series."""

    __tablename__ = "economic_event_occurrences"
    __table_args__ = (
        Index("ix_econ_occ_series_sched", "series_id", "scheduled_at"),
        CheckConstraint("impact_level IN ('LOW', 'MEDIUM', 'HIGH')", name="ck_econ_occ_impact"),
        CheckConstraint(
            "status IN ('SCHEDULED', 'RELEASED', 'REVISED')", name="ck_econ_occ_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    series_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("economic_series.id", ondelete="CASCADE"), nullable=False
    )
    occurrence_code: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    impact_level: Mapped[str] = mapped_column(String(16), nullable=False, default="HIGH")
    scheduled_at: Mapped[datetime | None] = mapped_column(UTCDatetime(), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(UTCDatetime(), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="SCHEDULED")
    created_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    series: Mapped[EconomicSeries] = relationship()

    @validates("scheduled_at", "released_at", "created_at")
    def _validate_ts(self, key: str, value: datetime | None) -> datetime | None:
        return ensure_utc_datetime(value, key)


class EconomicObservation(Base):
    """Point-in-time macroeconomic data release with explicit vintage and release timestamp."""

    __tablename__ = "economic_observations"
    __table_args__ = (
        UniqueConstraint(
            "series_id", "observation_date", "revision_no", name="uq_econ_obs_series_date_rev"
        ),
        Index("ix_econ_obs_event_released", "series_id", "released_at"),
        Index(
            "ix_econ_obs_pit",
            "series_id",
            "observation_date",
            "released_at",
            "revision_no",
        ),
        CheckConstraint("revision_no >= 0", name="ck_econ_obs_rev_nonneg"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    series_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("economic_series.id", ondelete="CASCADE"), nullable=False
    )
    occurrence_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("economic_event_occurrences.id", ondelete="SET NULL"), nullable=True
    )
    raw_payload_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("raw_ingestion_payloads.id", ondelete="SET NULL"), nullable=True
    )
    observation_date: Mapped[date] = mapped_column(Date, nullable=False)
    released_at: Mapped[datetime] = mapped_column(UTCDatetime(), nullable=False)
    vintage_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    value: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    previous_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    forecast_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ingested_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    series: Mapped[EconomicSeries] = relationship()
    occurrence: Mapped[EconomicEventOccurrence | None] = relationship()
    raw_payload: Mapped[RawIngestionPayload | None] = relationship()

    @validates("released_at", "ingested_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res


class NewsArticle(Base):
    """Collected financial news article with source verification and FinBERT sentiment."""

    __tablename__ = "news_articles"
    __table_args__ = (
        Index("ix_news_pub_status", "published_at", "verification_status"),
        CheckConstraint(
            "verification_status IN ('VERIFIED', 'CORROBORATED', 'UNVERIFIED', 'FLAGGED')",
            name="ck_news_verification_status",
        ),
        CheckConstraint("corroboration_count >= 0", name="ck_news_corroboration_nonneg"),
        CheckConstraint(
            "(finbert_pos IS NULL OR (finbert_pos >= 0 AND finbert_pos <= 1)) "
            "AND (finbert_neg IS NULL OR (finbert_neg >= 0 AND finbert_neg <= 1)) "
            "AND (finbert_neu IS NULL OR (finbert_neu >= 0 AND finbert_neu <= 1))",
            name="ck_news_finbert_probs",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("data_sources.id", ondelete="RESTRICT"), nullable=False
    )
    raw_payload_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("raw_ingestion_payloads.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    published_at: Mapped[datetime] = mapped_column(UTCDatetime(), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )
    raw_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="UNVERIFIED"
    )
    corroboration_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    macro_tags: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    finbert_label: Mapped[str | None] = mapped_column(String(16), nullable=True)
    finbert_pos: Mapped[Decimal | None] = mapped_column(Numeric(8, 6), nullable=True)
    finbert_neg: Mapped[Decimal | None] = mapped_column(Numeric(8, 6), nullable=True)
    finbert_neu: Mapped[Decimal | None] = mapped_column(Numeric(8, 6), nullable=True)
    sentiment_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 6), nullable=True)
    sentiment_model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)

    source: Mapped[DataSource] = relationship()
    raw_payload: Mapped[RawIngestionPayload | None] = relationship()
    asset_links: Mapped[list["NewsAssetLink"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )

    @validates("published_at", "fetched_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res


class NewsAssetLink(Base):
    """Many-to-many link associating verified news articles with bullion assets."""

    __tablename__ = "news_asset_links"
    __table_args__ = (
        UniqueConstraint("article_id", "asset_id", name="uq_news_asset_link"),
        CheckConstraint(
            "relevance_score >= 0 AND relevance_score <= 1", name="ck_news_asset_relevance"
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("news_articles.id", ondelete="CASCADE"), nullable=False
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"), nullable=False
    )
    relevance_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=Decimal("1.0000")
    )
    matched_keywords: Mapped[list[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    article: Mapped[NewsArticle] = relationship(back_populates="asset_links")
    asset: Mapped[Asset] = relationship()

    @validates("created_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res


class MarketIndicator(Base):
    """Computed technical, landed-parity, spread, and cross-asset indicators."""

    __tablename__ = "market_indicators"
    __table_args__ = (
        UniqueConstraint(
            "asset_id",
            "timeframe",
            "indicator_timestamp",
            "indicator_name",
            name="uq_mkt_ind_asset_tf_ts_name",
        ),
        Index("ix_mkt_ind_asset_name_ts", "asset_id", "indicator_name", "indicator_timestamp"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"), nullable=False
    )
    timeframe: Mapped[str] = mapped_column(String(16), nullable=False)
    indicator_timestamp: Mapped[datetime] = mapped_column(UTCDatetime(), nullable=False)
    indicator_name: Mapped[str] = mapped_column(String(64), nullable=False)
    indicator_value: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    metadata_json: Mapped[dict[str, object]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    computed_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    asset: Mapped[Asset] = relationship()

    @validates("indicator_timestamp", "computed_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res


class MLModel(Base):
    """Versioned forecasting model registry and walk-forward evaluation summary."""

    __tablename__ = "ml_models"
    __table_args__ = (
        Index("ix_ml_models_asset_horizon_active", "asset_id", "horizon", "is_active"),
        CheckConstraint("horizon IN ('INTRADAY', '1D', '7D', '30D')", name="ck_ml_models_horizon"),
        CheckConstraint("train_end >= train_start", name="ck_ml_models_train_window"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="CASCADE"), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False)
    hyperparams: Mapped[dict[str, object]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    feature_schema_version: Mapped[str] = mapped_column(String(32), nullable=False)
    train_start: Mapped[datetime] = mapped_column(UTCDatetime(), nullable=False)
    train_end: Mapped[datetime] = mapped_column(UTCDatetime(), nullable=False)
    metrics_summary: Mapped[dict[str, object]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    artifact_path: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    asset: Mapped[Asset] = relationship()

    @validates("train_start", "train_end", "created_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res


class Prediction(Base):
    """Immutable prediction audit record storing price snapshot, bounds, and features."""

    __tablename__ = "predictions"
    __table_args__ = (
        Index("ix_predictions_status_target", "status", "target_at"),
        Index(
            "ix_predictions_asset_horizon_created",
            "asset_id",
            "horizon",
            "prediction_created_at",
        ),
        CheckConstraint("horizon IN ('INTRADAY', '1D', '7D', '30D')", name="ck_pred_horizon"),
        CheckConstraint(
            "market_price_at_creation > 0 AND predicted_price > 0 AND lower_bound > 0",
            name="ck_pred_positive_prices",
        ),
        CheckConstraint(
            "lower_bound <= predicted_price AND predicted_price <= upper_bound",
            name="ck_pred_bounds_order",
        ),
        CheckConstraint("target_at > prediction_created_at", name="ck_pred_target_future"),
        CheckConstraint(
            "confidence_level > 0 AND confidence_level <= 1", name="ck_pred_confidence"
        ),
        CheckConstraint(
            "status IN ('PENDING', 'RESOLVED', 'EXPIRED', 'VOID')", name="ck_pred_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    )
    model_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ml_models.id", ondelete="RESTRICT"), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    horizon: Mapped[str] = mapped_column(String(16), nullable=False)
    prediction_created_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )
    market_price_at_creation: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    price_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    price_unit: Mapped[str] = mapped_column(String(16), nullable=False)
    target_at: Mapped[datetime] = mapped_column(UTCDatetime(), nullable=False)
    predicted_price: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    lower_bound: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    upper_bound: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    confidence_level: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, default=Decimal("0.9000")
    )
    feature_schema_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v1.0")
    feature_snapshot_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    feature_snapshot: Mapped[dict[str, object]] = mapped_column(JSONVariant, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")

    asset: Mapped[Asset] = relationship()
    model: Mapped[MLModel] = relationship()
    result: Mapped["PredictionResult | None"] = relationship(
        back_populates="prediction", cascade="all, delete-orphan", uselist=False
    )

    @validates("prediction_created_at", "target_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res

    @validates("market_price_at_creation", "predicted_price", "lower_bound", "upper_bound")
    def _validate_prices(self, key: str, value: Decimal | int | float | str) -> Decimal:
        dec = ensure_decimal(value, key)
        assert dec is not None
        if dec <= 0:
            raise ValueError(f"{key} must be strictly positive, got {dec}")
        return dec


class PredictionResult(Base):
    """Resolved outcome and error metrics for an immutable prediction audit."""

    __tablename__ = "prediction_results"
    __table_args__ = (
        CheckConstraint(
            "actual_price IS NULL OR actual_price > 0", name="ck_pred_results_actual_pos"
        ),
        CheckConstraint(
            "absolute_error IS NULL OR absolute_error >= 0",
            name="ck_pred_results_abs_err_nonneg",
        ),
        CheckConstraint(
            "resolution_status IN "
            "('PENDING', 'RESOLVED', 'EXPIRED_NO_DATA', 'AMBIGUOUS_SOURCE', 'VOID')",
            name="ck_pred_results_status",
        ),
        CheckConstraint(
            "("
            "resolution_status = 'RESOLVED' "
            "AND actual_price IS NOT NULL AND actual_price > 0 "
            "AND actual_price_timestamp IS NOT NULL "
            "AND resolution_source_id IS NOT NULL "
            "AND resolved_at IS NOT NULL "
            "AND signed_error IS NOT NULL "
            "AND absolute_error IS NOT NULL "
            "AND percentage_error IS NOT NULL "
            "AND direction_correct IS NOT NULL "
            "AND within_bounds IS NOT NULL"
            ") OR ("
            "resolution_status IN ('PENDING', 'EXPIRED_NO_DATA', 'AMBIGUOUS_SOURCE', 'VOID') "
            "AND actual_price IS NULL "
            "AND signed_error IS NULL "
            "AND absolute_error IS NULL"
            ")",
            name="ck_pred_results_consistency",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    prediction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("predictions.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    actual_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    signed_error: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    absolute_error: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    percentage_error: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    direction_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    within_bounds: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    actual_price_timestamp: Mapped[datetime | None] = mapped_column(UTCDatetime(), nullable=True)
    resolution_source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )
    resolution_status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDatetime(), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    prediction: Mapped[Prediction] = relationship(back_populates="result")
    resolution_source: Mapped[DataSource | None] = relationship()

    @validates("actual_price_timestamp", "resolved_at")
    def _validate_ts(self, key: str, value: datetime | None) -> datetime | None:
        return ensure_utc_datetime(value, key)


@event.listens_for(Prediction, "before_update")
def _prevent_prediction_update(_mapper, _connection, _target) -> None:
    """Enforce immutability of Prediction rows after initial insert."""
    raise ValueError("Prediction records are immutable after creation and cannot be modified.")


class User(Base):
    """Platform operator and analyst accounts linked optionally to Supabase Auth."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('ADMIN', 'ANALYST', 'VIEWER')", name="ck_users_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    supabase_user_id: Mapped[uuid.UUID | None] = mapped_column(unique=True, nullable=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="VIEWER")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDatetime(),
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
        nullable=False,
    )

    alert_rules: Mapped[list["UserAlertRule"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    telegram_subscriptions: Mapped[list["TelegramSubscription"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    @validates("created_at", "updated_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res


class UserAlertRule(Base):
    """User-configured alert rules evaluated against prices, spreads, and forecasts."""

    __tablename__ = "user_alert_rules"
    __table_args__ = (
        CheckConstraint("cooldown_minutes > 0", name="ck_alert_rules_cooldown"),
        CheckConstraint(
            "rule_type IN ('PRICE_THRESHOLD', 'SPREAD_THRESHOLD', "
            "'FORECAST_MOVE', 'MACRO_RELEASE')",
            name="ck_alert_rules_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    asset_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("assets.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    rule_type: Mapped[str] = mapped_column(String(32), nullable=False)
    condition_config: Mapped[dict[str, object]] = mapped_column(JSONVariant, nullable=False)
    cooldown_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_triggered_at: Mapped[datetime | None] = mapped_column(UTCDatetime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    user: Mapped[User] = relationship(back_populates="alert_rules")
    asset: Mapped[Asset | None] = relationship()

    @validates("last_triggered_at", "created_at")
    def _validate_ts(self, key: str, value: datetime | None) -> datetime | None:
        return ensure_utc_datetime(value, key)


class TelegramSubscription(Base):
    """Telegram chat delivery targets subscribed to a user's alerts."""

    __tablename__ = "telegram_subscriptions"
    __table_args__ = (
        UniqueConstraint("user_id", "chat_id", name="uq_tg_sub_user_chat"),
        Index("ix_tg_sub_chat_active", "chat_id", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    chat_id: Mapped[str] = mapped_column(String(64), nullable=False)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    subscribed_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )
    last_notified_at: Mapped[datetime | None] = mapped_column(UTCDatetime(), nullable=True)

    user: Mapped[User] = relationship(back_populates="telegram_subscriptions")

    @validates("subscribed_at", "last_notified_at")
    def _validate_ts(self, key: str, value: datetime | None) -> datetime | None:
        return ensure_utc_datetime(value, key)


class AlertDelivery(Base):
    """Audit log of outbound alert deliveries via NotificationChannel."""

    __tablename__ = "alert_deliveries"
    __table_args__ = (
        CheckConstraint("status IN ('SENT', 'FAILED', 'SKIPPED')", name="ck_alert_deliv_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("user_alert_rules.id", ondelete="SET NULL"), nullable=True
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notification_channels.id", ondelete="RESTRICT"), nullable=False
    )
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("telegram_subscriptions.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    message_preview: Mapped[str] = mapped_column(Text, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime] = mapped_column(
        UTCDatetime(), default=utcnow, server_default=func.now(), nullable=False
    )

    channel: Mapped[NotificationChannel] = relationship()

    @validates("sent_at")
    def _validate_ts(self, key: str, value: datetime) -> datetime:
        res = ensure_utc_datetime(value, key)
        assert res is not None
        return res
