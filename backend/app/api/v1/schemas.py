"""Pydantic v2 response schemas for the Aurum Intelligence REST API."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    db_ok: bool
    db_error: str | None = None
    environment: str
    version: str
    timestamp: datetime


class SourceStatusItem(BaseModel):
    code: str
    name: str
    category: str
    is_configured: bool
    status: str
    required_env_vars: list[str]
    supported_timeframes: list[str] = Field(default_factory=list)
    trust_tier: int | None = None
    is_verified: bool | None = None
    last_fetch_at: datetime | None = None
    last_fetch_status: str | None = None
    message: str


class NotificationChannelStatusItem(BaseModel):
    code: str
    name: str
    channel_type: str
    is_configured: bool
    is_enabled: bool
    status: str
    required_env_vars: list[str]
    message: str


class SourcesStatusResponse(BaseModel):
    status: str
    connected_sources: int
    total_sources: int
    sources: list[SourceStatusItem]
    notification_channels: list[NotificationChannelStatusItem] = Field(default_factory=list)


class AssetOverviewItem(BaseModel):
    symbol: str
    name: str
    metal: str
    market: str
    exchange: str
    currency: str
    unit: str
    purity: str
    status: str
    latest_close: Decimal | None = None
    timeframe: str | None = None
    price_timestamp: datetime | None = None
    calculated_intl_inr_parity: Decimal | None = None
    actual_india_market_inr: Decimal | None = None
    landed_parity_inr: Decimal | None = None
    premium_discount_pct: Decimal | None = None
    normalization_basis: str = "NONE"
    fx_observation_date: date | None = None
    data_quality_flags: dict[str, object] = Field(default_factory=dict)


class MarketOverviewResponse(BaseModel):
    status: str
    message: str
    usdinr_rate: Decimal | None = None
    usdinr_observation_date: date | None = None
    assets: list[AssetOverviewItem]


class MarketPriceItem(BaseModel):
    symbol: str
    metal: str
    market: str
    source_code: str
    timeframe: str
    price_timestamp: datetime
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    volume: Decimal | None = None
    open_interest: Decimal | None = None
    original_currency: str
    original_unit: str
    usdinr_rate: Decimal | None = None
    fx_observation_date: date | None = None
    calculated_intl_inr_parity: Decimal | None = None
    actual_india_market_inr: Decimal | None = None
    landed_parity_inr: Decimal | None = None
    premium_discount_pct: Decimal | None = None
    normalization_basis: str = "NONE"
    data_quality_flags: dict[str, object] = Field(default_factory=dict)


class MarketPricesResponse(BaseModel):
    status: str
    message: str
    supported_timeframes: list[str] = Field(default_factory=list)
    count: int
    prices: list[MarketPriceItem]


class MarketHistoryCandle(BaseModel):
    price_timestamp: datetime
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    volume: Decimal | None = None
    open_interest: Decimal | None = None
    original_currency: str
    original_unit: str
    source_code: str
    data_quality_flags: dict[str, object] = Field(default_factory=dict)


class MarketHistoryResponse(BaseModel):
    symbol: str
    timeframe: str
    status: str
    message: str
    supported_timeframes: list[str] = Field(default_factory=list)
    original_currency: str | None = None
    original_unit: str | None = None
    count: int
    candles: list[MarketHistoryCandle]


class PredictionAuditItem(BaseModel):
    id: uuid.UUID
    symbol: str
    horizon: str
    prediction_created_at: datetime
    market_price_at_creation: Decimal
    price_currency: str
    price_unit: str
    target_at: datetime
    predicted_price: Decimal
    lower_bound: Decimal
    upper_bound: Decimal
    confidence_level: Decimal
    model_version: str
    feature_schema_version: str = "v1.0"
    feature_snapshot: dict[str, object]
    status: str
    actual_price: Decimal | None = None
    signed_error: Decimal | None = None
    absolute_error: Decimal | None = None
    percentage_error: Decimal | None = None
    direction_correct: bool | None = None
    within_bounds: bool | None = None
    actual_price_timestamp: datetime | None = None
    resolution_source_code: str | None = None
    resolution_status: str | None = None
    resolved_at: datetime | None = None


class PredictionsLatestResponse(BaseModel):
    status: str
    ml_engine_status: str
    message: str
    count: int
    predictions: list[PredictionAuditItem]


class MacroSeriesItem(BaseModel):
    series_code: str
    title: str
    region: str
    category: str
    frequency: str
    unit: str
    source_code: str
    is_configured: bool
    latest_value: Decimal | None = None
    previous_value: Decimal | None = None
    delta: Decimal | None = None
    observation_date: date | None = None
    released_at: datetime | None = None


class EconomicOccurrenceItem(BaseModel):
    occurrence_code: str
    series_code: str
    region: str
    title: str
    impact_level: str
    scheduled_at: datetime | None = None
    released_at: datetime | None = None
    status: str


class MacroIntelligenceResponse(BaseModel):
    status: str
    message: str
    fred_configured: bool
    series: list[MacroSeriesItem]
    occurrences: list[EconomicOccurrenceItem]


class NewsArticleItem(BaseModel):
    id: uuid.UUID
    source_code: str
    source_name: str
    title: str
    url: str
    published_at: datetime
    fetched_at: datetime
    raw_summary: str | None = None
    verification_status: str
    corroboration_count: int
    macro_tags: list[str]
    linked_symbols: list[str]
    finbert_label: str | None = None
    finbert_pos: Decimal | None = None
    finbert_neg: Decimal | None = None
    finbert_neu: Decimal | None = None
    sentiment_score: Decimal | None = None
    sentiment_model_version: str | None = None


class NewsIntelligenceResponse(BaseModel):
    status: str
    message: str
    news_provider_configured: bool
    count: int
    articles: list[NewsArticleItem]


class LiveAccuracySummary(BaseModel):
    sample_count: int
    mae: float | None = None
    rmse: float | None = None
    mape: float | None = None
    directional_accuracy: float | None = None
    interval_coverage: float | None = None


class MLModelPerformanceItem(BaseModel):
    id: uuid.UUID
    symbol: str
    model_version: str
    horizon: str
    algorithm: str
    feature_schema_version: str
    train_start: datetime
    train_end: datetime
    metrics_summary: dict[str, object]
    is_active: bool
    created_at: datetime


class ModelPerformanceResponse(BaseModel):
    status: str
    message: str
    live_accuracy: LiveAccuracySummary
    models: list[MLModelPerformanceItem]


class AlertRuleCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=128)
    symbol: str | None = None
    rule_type: str = Field(
        ..., pattern="^(PRICE_THRESHOLD|SPREAD_THRESHOLD|FORECAST_MOVE|MACRO_RELEASE)$"
    )
    condition_config: dict[str, object]
    cooldown_minutes: int = Field(default=60, ge=1, le=10080)


class AlertRuleItem(BaseModel):
    id: uuid.UUID
    name: str
    symbol: str | None = None
    rule_type: str
    condition_config: dict[str, object]
    cooldown_minutes: int
    is_enabled: bool
    last_triggered_at: datetime | None = None
    created_at: datetime


class AlertRulesResponse(BaseModel):
    count: int
    rules: list[AlertRuleItem]


class TelegramSubscribeRequest(BaseModel):
    chat_id: str = Field(..., min_length=1, max_length=64)
    username: str | None = Field(default=None, max_length=64)


class TelegramSubscriptionItem(BaseModel):
    id: uuid.UUID
    chat_id: str
    username: str | None = None
    is_verified: bool
    is_active: bool
    subscribed_at: datetime
    last_notified_at: datetime | None = None


class TelegramSubscriptionsResponse(BaseModel):
    count: int
    subscriptions: list[TelegramSubscriptionItem]


class AlertDeliveryItem(BaseModel):
    id: uuid.UUID
    channel_code: str
    rule_id: uuid.UUID | None = None
    subscription_id: uuid.UUID | None = None
    status: str
    message_preview: str
    error_message: str | None = None
    sent_at: datetime


class AlertDeliveriesResponse(BaseModel):
    count: int
    deliveries: list[AlertDeliveryItem]


class TelegramTestRequest(BaseModel):
    chat_id: str = Field(..., min_length=1, max_length=64)
    message: str = Field(
        default="*Aurum Intelligence*: Test Telegram notification verified.",
        min_length=1,
        max_length=1000,
    )


class TelegramTestResponse(BaseModel):
    ok: bool
    error_message: str | None = None


class SyncCycleResponse(BaseModel):
    status: str
    details: dict[str, object]


class ActionRunResponse(BaseModel):
    status: str
    message: str
    record_id: uuid.UUID | None = None
