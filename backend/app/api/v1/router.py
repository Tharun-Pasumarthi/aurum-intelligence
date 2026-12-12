"""Version 1 REST API router for Aurum Intelligence."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.alerts.service import (
    create_user_rule,
    delete_user_rule,
    list_user_deliveries,
    list_user_rules,
    list_user_subscriptions,
    register_telegram_subscription,
    send_telegram_message,
)
from app.audit.service import record_prediction_audit
from app.backtesting.engine import execute_and_store_backtest, get_model_performance_report
from app.core.config import Settings, get_settings
from app.core.redaction import redact_text
from app.core.security import get_current_user
from app.db.models import (
    AlertDelivery,
    Asset,
    NotificationChannel,
    TelegramSubscription,
    User,
)
from app.db.session import check_database_health, get_db
from app.forecasting.engine import train_and_forecast_horizon
from app.macro.service import get_macro_intelligence
from app.news.service import list_news_intelligence
from app.services.markets import get_market_history, get_market_overview, get_market_prices
from app.services.predictions import get_latest_predictions
from app.services.sources import get_sources_status
from app.worker.runner import run_full_sync_cycle

from .schemas import (
    ActionRunResponse,
    AlertDeliveriesResponse,
    AlertRuleCreateRequest,
    AlertRuleItem,
    AlertRulesResponse,
    HealthResponse,
    MacroIntelligenceResponse,
    MarketHistoryResponse,
    MarketOverviewResponse,
    MarketPricesResponse,
    ModelPerformanceResponse,
    NewsIntelligenceResponse,
    PredictionsLatestResponse,
    SourcesStatusResponse,
    SyncCycleResponse,
    TelegramSubscribeRequest,
    TelegramSubscriptionItem,
    TelegramSubscriptionsResponse,
    TelegramTestRequest,
    TelegramTestResponse,
)

router = APIRouter(prefix="/api/v1")


@router.get(
    "/health",
    response_model=HealthResponse,
    tags=["Health"],
    summary="API & Database Health Check",
)
async def health_check(
    db: AsyncSession | None = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Return service health, environment info, and live SQLAlchemy database connectivity."""
    db_ok, db_error = await check_database_health(db)
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        db_ok=db_ok,
        db_error=db_error,
        environment=settings.app_env,
        version=settings.app_version,
        timestamp=datetime.now(UTC),
    )


@router.get(
    "/sources/status",
    response_model=SourcesStatusResponse,
    tags=["Sources"],
    summary="Data Source Connection Status",
)
async def sources_status(
    db: AsyncSession | None = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SourcesStatusResponse:
    """Inspect configured provider environment variables and latest fetch telemetry."""
    payload = await get_sources_status(db, settings)
    return SourcesStatusResponse(**payload)  # type: ignore[arg-type]


@router.get(
    "/market/overview",
    response_model=MarketOverviewResponse,
    tags=["Market"],
    summary="Bullion Market Overview",
)
async def market_overview(
    metal: str | None = Query(default=None, pattern="^(GOLD|SILVER)$"),
    market: str | None = Query(default=None, pattern="^(INTL|INDIA)$"),
    db: AsyncSession | None = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MarketOverviewResponse:
    """Return latest stored prices per asset or `not_connected` when sources lack data."""
    payload = await get_market_overview(db, settings, metal=metal, market=market)
    return MarketOverviewResponse(**payload)  # type: ignore[arg-type]


@router.get(
    "/market/prices",
    response_model=MarketPricesResponse,
    tags=["Market"],
    summary="Latest Market Prices",
)
async def market_prices(
    symbol: str | None = Query(default=None, description="Canonical asset symbol, e.g. XAUUSD"),
    metal: str | None = Query(default=None, pattern="^(GOLD|SILVER)$"),
    market: str | None = Query(default=None, pattern="^(INTL|INDIA)$"),
    timeframe: str = Query(default="1d", pattern="^(1m|5m|15m|1h|1d|1w|1mo)$"),
    limit: int = Query(default=50, ge=1, le=500),
    db: AsyncSession | None = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MarketPricesResponse:
    """Return stored market price records preserving original currency and unit."""
    payload = await get_market_prices(
        db, settings, symbol=symbol, metal=metal, market=market, timeframe=timeframe, limit=limit
    )
    return MarketPricesResponse(**payload)  # type: ignore[arg-type]


@router.get(
    "/market/history",
    response_model=MarketHistoryResponse,
    tags=["Market"],
    summary="Historical OHLCV Series",
)
async def market_history(
    symbol: str = Query(..., description="Canonical asset symbol, e.g. XAUUSD or MCX_GOLD"),
    timeframe: str = Query(default="1d", pattern="^(1m|5m|15m|1h|1d|1w|1mo)$"),
    start: datetime | None = Query(default=None, description="Inclusive UTC start timestamp"),
    end: datetime | None = Query(default=None, description="Inclusive UTC end timestamp"),
    limit: int = Query(default=200, ge=1, le=1000),
    db: AsyncSession | None = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MarketHistoryResponse:
    """Return chronological OHLCV history for an asset or `not_connected` if unpopulated."""
    try:
        payload = await get_market_history(
            db, settings, symbol=symbol, timeframe=timeframe, start=start, end=end, limit=limit
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return MarketHistoryResponse(**payload)  # type: ignore[arg-type]


@router.get(
    "/predictions/latest",
    response_model=PredictionsLatestResponse,
    tags=["Predictions"],
    summary="Latest Prediction Audits",
)
async def predictions_latest(
    symbol: str | None = Query(default=None, description="Filter by canonical symbol"),
    horizon: str | None = Query(default=None, pattern="^(INTRADAY|1D|7D|30D)$"),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession | None = Depends(get_db),
) -> PredictionsLatestResponse:
    """Return latest stored prediction audits, or `not_available` before ML models are active."""
    payload = await get_latest_predictions(db, symbol=symbol, horizon=horizon, limit=limit)
    return PredictionsLatestResponse(**payload)  # type: ignore[arg-type]


@router.get(
    "/macro",
    response_model=MacroIntelligenceResponse,
    tags=["Macro"],
    summary="Macroeconomic Indicators & Economic Calendar",
)
async def macro_intelligence(
    db: AsyncSession | None = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MacroIntelligenceResponse:
    """Return latest macro series values, calculated 10Y-2Y spread, and scheduled events."""
    payload = await get_macro_intelligence(db, settings)
    return MacroIntelligenceResponse(**payload)  # type: ignore[arg-type]


@router.get(
    "/news",
    response_model=NewsIntelligenceResponse,
    tags=["News"],
    summary="Source-Verified News & FinBERT Sentiment",
)
async def news_intelligence(
    metal: str | None = Query(default=None, pattern="^(GOLD|SILVER)$"),
    verification_status: str | None = Query(
        default=None, pattern="^(VERIFIED|CORROBORATED|UNVERIFIED|FLAGGED)$"
    ),
    limit: int = Query(default=30, ge=1, le=100),
    db: AsyncSession | None = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> NewsIntelligenceResponse:
    """Return stored source-verified financial articles and sentiment scores."""
    payload = await list_news_intelligence(
        db, settings, metal=metal, verification_status=verification_status, limit=limit
    )
    return NewsIntelligenceResponse(**payload)  # type: ignore[arg-type]


@router.get(
    "/models/performance",
    response_model=ModelPerformanceResponse,
    tags=["Models"],
    summary="Walk-Forward Backtests & Realized Accuracy",
)
async def model_performance(
    db: AsyncSession | None = Depends(get_db),
) -> ModelPerformanceResponse:
    """Return walk-forward backtest history and aggregate realized prediction KPIs."""
    payload = await get_model_performance_report(db)
    return ModelPerformanceResponse(**payload)  # type: ignore[arg-type]


@router.get(
    "/alerts/rules",
    response_model=AlertRulesResponse,
    tags=["Alerts"],
    summary="List Authenticated User Alert Rules",
)
async def alerts_list_rules(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AlertRulesResponse:
    rules = await list_user_rules(db, current_user.id)
    return AlertRulesResponse(
        count=len(rules),
        rules=[AlertRuleItem(**r) for r in rules],  # type: ignore[arg-type]
    )


@router.post(
    "/alerts/rules",
    response_model=AlertRuleItem,
    status_code=status.HTTP_201_CREATED,
    tags=["Alerts"],
    summary="Create User Alert Rule",
)
async def alerts_create_rule(
    body: AlertRuleCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AlertRuleItem:
    try:
        created = await create_user_rule(
            db,
            current_user.id,
            name=body.name,
            rule_type=body.rule_type,
            condition_config=body.condition_config,
            symbol=body.symbol,
            cooldown_minutes=body.cooldown_minutes,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return AlertRuleItem(**created)  # type: ignore[arg-type]


@router.delete(
    "/alerts/rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Alerts"],
    summary="Delete User Alert Rule",
)
async def alerts_delete_rule(
    rule_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    deleted = await delete_user_rule(db, current_user.id, rule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Alert rule not found.")


@router.get(
    "/alerts/telegram",
    response_model=TelegramSubscriptionsResponse,
    tags=["Alerts"],
    summary="List Authenticated User Telegram Subscriptions",
)
async def alerts_list_telegram(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TelegramSubscriptionsResponse:
    subs = await list_user_subscriptions(db, current_user.id)
    return TelegramSubscriptionsResponse(
        count=len(subs),
        subscriptions=[
            TelegramSubscriptionItem.model_validate(s, from_attributes=True) for s in subs
        ],
    )


@router.post(
    "/alerts/telegram",
    response_model=TelegramSubscriptionItem,
    status_code=status.HTTP_201_CREATED,
    tags=["Alerts"],
    summary="Subscribe Telegram Chat ID",
)
async def alerts_subscribe_telegram(
    body: TelegramSubscribeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TelegramSubscriptionItem:
    sub = await register_telegram_subscription(
        db, current_user.id, chat_id=body.chat_id, username=body.username
    )
    return TelegramSubscriptionItem.model_validate(sub, from_attributes=True)


@router.get(
    "/alerts/deliveries",
    response_model=AlertDeliveriesResponse,
    tags=["Alerts"],
    summary="List User Alert Delivery History",
)
async def alerts_list_deliveries(
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AlertDeliveriesResponse:
    items = await list_user_deliveries(db, current_user.id, limit=limit)
    return AlertDeliveriesResponse(count=len(items), deliveries=items)  # type: ignore[arg-type]


@router.post(
    "/alerts/test",
    response_model=TelegramTestResponse,
    tags=["Alerts"],
    summary="Send Test Telegram Notification",
)
async def alerts_send_test(
    body: TelegramTestRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TelegramTestResponse:
    sub = await db.scalar(
        select(TelegramSubscription).where(
            TelegramSubscription.user_id == current_user.id,
            TelegramSubscription.chat_id == body.chat_id.strip(),
        )
    )
    if sub is None:
        raise HTTPException(
            status_code=403,
            detail="Subscribe and verify this Telegram chat ID before sending a test alert.",
        )

    ok, err = await send_telegram_message(
        settings.telegram_bot_token,
        body.chat_id,
        body.message,
        enabled=settings.telegram_enabled,
    )
    channel = await db.scalar(
        select(NotificationChannel).where(NotificationChannel.code == "telegram")
    )
    if channel is not None:
        db.add(
            AlertDelivery(
                channel_id=channel.id,
                subscription_id=sub.id,
                status="SENT" if ok else "FAILED",
                message_preview=body.message[:240],
                error_message=redact_text(err) if err else None,
            )
        )
        if ok:
            sub.last_notified_at = datetime.now(UTC)
        await db.commit()
    return TelegramTestResponse(ok=ok, error_message=err)


@router.post(
    "/ingestion/sync",
    response_model=SyncCycleResponse,
    tags=["Operations"],
    summary="Trigger On-Demand Data Ingestion & Resolution",
)
async def trigger_sync_cycle(
    include_forecasts: bool = Query(default=False),
    _current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SyncCycleResponse:
    details = await run_full_sync_cycle(db, settings, include_forecasts=include_forecasts)
    return SyncCycleResponse(status="ok", details=details)


@router.post(
    "/forecasts/run",
    response_model=ActionRunResponse,
    tags=["Operations"],
    summary="Generate & Record Multi-Horizon Forecast",
)
async def trigger_forecast(
    symbol: str = Query(default="XAUUSD"),
    horizon: str = Query(default="1D", pattern="^(INTRADAY|1D|7D|30D)$"),
    _current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ActionRunResponse:
    asset = await db.scalar(select(Asset).where(Asset.symbol == symbol.upper()))
    if asset is None:
        raise HTTPException(status_code=404, detail=f"Asset '{symbol}' not found.")
    try:
        fc = await train_and_forecast_horizon(db, asset, horizon, settings)
        pred = await record_prediction_audit(db, asset, fc)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ActionRunResponse(
        status="ok",
        message=f"Generated {horizon} forecast for {asset.symbol}.",
        record_id=pred.id,
    )


@router.post(
    "/backtesting/run",
    response_model=ActionRunResponse,
    tags=["Operations"],
    summary="Run Walk-Forward Historical Backtest",
)
async def trigger_backtest(
    symbol: str = Query(default="XAUUSD"),
    horizon: str = Query(default="1D", pattern="^(INTRADAY|1D|7D|30D)$"),
    strategy_type: str = Query(
        default="WALK_FORWARD_EXPANDING",
        pattern="^(WALK_FORWARD_EXPANDING|WALK_FORWARD_ROLLING)$",
    ),
    _current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ActionRunResponse:
    asset = await db.scalar(select(Asset).where(Asset.symbol == symbol.upper()))
    if asset is None:
        raise HTTPException(status_code=404, detail=f"Asset '{symbol}' not found.")
    try:
        model_rec = await execute_and_store_backtest(
            db, asset, horizon, settings, strategy_type=strategy_type
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ActionRunResponse(
        status="ok",
        message=f"Walk-forward backtest completed for {asset.symbol} {horizon}.",
        record_id=model_rec.id,
    )
