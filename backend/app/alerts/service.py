"""User alert rules, Telegram subscriptions, Bot API dispatch, and delivery auditing."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.redaction import redact_text
from app.db.models import (
    AlertDelivery,
    Asset,
    MarketPrice,
    NotificationChannel,
    Prediction,
    TelegramSubscription,
    UserAlertRule,
)

logger = logging.getLogger(__name__)


async def _get_telegram_channel(session: AsyncSession) -> NotificationChannel | None:
    return await session.scalar(
        select(NotificationChannel).where(NotificationChannel.code == "telegram")
    )


async def send_telegram_message(
    bot_token: str, chat_id: str, text: str, enabled: bool = True
) -> tuple[bool, str | None]:
    """Send a Markdown message via Telegram Bot API with secret-safe error redaction."""
    if not enabled:
        return False, "Telegram notifications are disabled in backend settings."
    if not bot_token.strip() or not chat_id.strip():
        return False, "Missing TELEGRAM_BOT_TOKEN or chat_id."

    url = f"https://api.telegram.org/bot{bot_token.strip()}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                url,
                json={"chat_id": chat_id.strip(), "text": text, "parse_mode": "Markdown"},
            )
            resp.raise_for_status()
        return True, None
    except Exception as exc:
        clean_err = redact_text(str(exc))
        logger.error("Telegram send failed: %s", clean_err)
        return False, clean_err


async def list_user_rules(session: AsyncSession, user_id: uuid.UUID) -> list[dict[str, object]]:
    """List alert rules belonging strictly to the authenticated user."""
    rows = (
        await session.execute(
            select(UserAlertRule, Asset.symbol)
            .outerjoin(Asset, UserAlertRule.asset_id == Asset.id)
            .where(UserAlertRule.user_id == user_id)
            .order_by(UserAlertRule.created_at.desc())
        )
    ).all()
    return [
        {
            "id": rule.id,
            "name": rule.name,
            "symbol": sym,
            "rule_type": rule.rule_type,
            "condition_config": rule.condition_config,
            "cooldown_minutes": rule.cooldown_minutes,
            "is_enabled": rule.is_enabled,
            "last_triggered_at": rule.last_triggered_at,
            "created_at": rule.created_at,
        }
        for rule, sym in rows
    ]


async def create_user_rule(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    name: str,
    rule_type: str,
    condition_config: dict[str, object],
    symbol: str | None = None,
    cooldown_minutes: int = 60,
) -> dict[str, object]:
    """Create a user-owned alert rule."""
    asset_id = None
    resolved_symbol = None
    if symbol:
        asset = await session.scalar(select(Asset).where(Asset.symbol == symbol.upper()))
        if asset is None:
            raise LookupError(f"Asset '{symbol}' not found.")
        asset_id = asset.id
        resolved_symbol = asset.symbol

    rule = UserAlertRule(
        user_id=user_id,
        asset_id=asset_id,
        name=name.strip(),
        rule_type=rule_type.upper(),
        condition_config=condition_config,
        cooldown_minutes=cooldown_minutes,
        is_enabled=True,
    )
    session.add(rule)
    await session.commit()
    await session.refresh(rule)
    return {
        "id": rule.id,
        "name": rule.name,
        "symbol": resolved_symbol,
        "rule_type": rule.rule_type,
        "condition_config": rule.condition_config,
        "cooldown_minutes": rule.cooldown_minutes,
        "is_enabled": rule.is_enabled,
        "last_triggered_at": rule.last_triggered_at,
        "created_at": rule.created_at,
    }


async def delete_user_rule(session: AsyncSession, user_id: uuid.UUID, rule_id: uuid.UUID) -> bool:
    """Delete an alert rule only if owned by user_id."""
    rule = await session.scalar(
        select(UserAlertRule).where(
            UserAlertRule.id == rule_id,
            UserAlertRule.user_id == user_id,
        )
    )
    if rule is None:
        return False
    await session.delete(rule)
    await session.commit()
    return True


async def list_user_subscriptions(
    session: AsyncSession, user_id: uuid.UUID
) -> list[TelegramSubscription]:
    """List Telegram chat subscriptions owned strictly by user_id."""
    return list(
        await session.scalars(
            select(TelegramSubscription)
            .where(TelegramSubscription.user_id == user_id)
            .order_by(TelegramSubscription.subscribed_at.desc())
        )
    )


async def register_telegram_subscription(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    chat_id: str,
    username: str | None = None,
) -> TelegramSubscription:
    """Idempotently register or reactivate a Telegram chat subscription for user_id."""
    clean_chat = chat_id.strip()
    existing = await session.scalar(
        select(TelegramSubscription).where(
            TelegramSubscription.user_id == user_id,
            TelegramSubscription.chat_id == clean_chat,
        )
    )
    if existing is not None:
        existing.username = username or existing.username
        existing.is_active = True
        await session.commit()
        await session.refresh(existing)
        return existing

    sub = TelegramSubscription(
        user_id=user_id,
        chat_id=clean_chat,
        username=username,
        is_verified=True,
        is_active=True,
    )
    session.add(sub)
    await session.commit()
    await session.refresh(sub)
    return sub


async def list_user_deliveries(
    session: AsyncSession, user_id: uuid.UUID, limit: int = 30
) -> list[dict[str, object]]:
    """List alert deliveries belonging strictly to user_id via rules or subscriptions."""
    rows = (
        await session.execute(
            select(AlertDelivery, NotificationChannel.code)
            .join(NotificationChannel, AlertDelivery.channel_id == NotificationChannel.id)
            .outerjoin(UserAlertRule, AlertDelivery.rule_id == UserAlertRule.id)
            .outerjoin(
                TelegramSubscription, AlertDelivery.subscription_id == TelegramSubscription.id
            )
            .where((UserAlertRule.user_id == user_id) | (TelegramSubscription.user_id == user_id))
            .order_by(AlertDelivery.sent_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "id": d.id,
            "channel_code": ch_code,
            "rule_id": d.rule_id,
            "subscription_id": d.subscription_id,
            "status": d.status,
            "message_preview": d.message_preview,
            "error_message": redact_text(d.error_message) if d.error_message else None,
            "sent_at": d.sent_at,
        }
        for d, ch_code in rows
    ]


async def evaluate_and_dispatch_alerts(session: AsyncSession, settings: Settings) -> int:
    """Evaluate active UserAlertRule rows, send Telegram alerts, and record AlertDelivery logs."""
    rules = list(
        await session.scalars(select(UserAlertRule).where(UserAlertRule.is_enabled.is_(True)))
    )
    if not rules:
        return 0

    channel = await _get_telegram_channel(session)
    if channel is None:
        return 0

    now = datetime.now(UTC)
    dispatched = 0

    for rule in rules:
        if rule.last_triggered_at is not None:
            last_ts = (
                rule.last_triggered_at.replace(tzinfo=UTC)
                if rule.last_triggered_at.tzinfo is None
                else rule.last_triggered_at
            )
            if now - last_ts < timedelta(minutes=rule.cooldown_minutes):
                continue

        cfg = rule.condition_config or {}
        message: str | None = None

        if rule.rule_type == "PRICE_THRESHOLD":
            symbol = str(cfg.get("symbol", "XAUUSD")).upper()
            operator = str(cfg.get("operator", "gte")).lower()
            threshold = float(cfg.get("threshold", 0))
            asset = await session.scalar(select(Asset).where(Asset.symbol == symbol))
            if asset is not None:
                latest = await session.scalar(
                    select(MarketPrice)
                    .where(MarketPrice.asset_id == asset.id)
                    .order_by(MarketPrice.price_timestamp.desc())
                    .limit(1)
                )
                if latest is not None:
                    price = float(latest.close_price)
                    hit = (price >= threshold) if operator == "gte" else (price <= threshold)
                    if hit:
                        message = (
                            f"*Aurum Price Alert ({rule.name})*\n"
                            f"{symbol}: `{price:.2f}` {latest.original_currency} "
                            f"({operator} `{threshold:.2f}`)"
                        )

        elif rule.rule_type == "SPREAD_THRESHOLD":
            metal = str(cfg.get("metal", "GOLD")).upper()
            threshold_pct = float(cfg.get("threshold_pct", 2.0))
            symbol = "XAUUSD" if metal == "GOLD" else "XAGUSD"
            asset = await session.scalar(select(Asset).where(Asset.symbol == symbol))
            if asset is not None:
                latest = await session.scalar(
                    select(MarketPrice)
                    .where(
                        MarketPrice.asset_id == asset.id,
                        MarketPrice.premium_discount_pct.is_not(None),
                    )
                    .order_by(MarketPrice.price_timestamp.desc())
                    .limit(1)
                )
                if latest is not None and latest.premium_discount_pct is not None:
                    prem_pct = float(latest.premium_discount_pct)
                    if abs(prem_pct) >= threshold_pct:
                        message = (
                            f"*Aurum Parity Alert ({rule.name})*\n"
                            f"{metal} India spread: `{prem_pct:.2f}%` "
                            f"(threshold `{threshold_pct:.2f}%`)"
                        )

        elif rule.rule_type == "FORECAST_MOVE":
            symbol = str(cfg.get("symbol", "XAUUSD")).upper()
            min_move_pct = float(cfg.get("min_move_pct", 1.5))
            asset = await session.scalar(select(Asset).where(Asset.symbol == symbol))
            if asset is not None:
                latest_pred = await session.scalar(
                    select(Prediction)
                    .where(Prediction.asset_id == asset.id)
                    .order_by(Prediction.prediction_created_at.desc())
                    .limit(1)
                )
                if latest_pred is not None and latest_pred.market_price_at_creation > 0:
                    move_pct = (
                        float(latest_pred.predicted_price - latest_pred.market_price_at_creation)
                        / float(latest_pred.market_price_at_creation)
                    ) * 100.0
                    if abs(move_pct) >= min_move_pct:
                        message = (
                            f"*Aurum Forecast Move ({rule.name})*\n"
                            f"{symbol} {latest_pred.horizon}: projected `{move_pct:+.2f}%` "
                            f"to `{latest_pred.predicted_price}` {latest_pred.price_currency}"
                        )

        if message is None:
            continue

        subs = list(
            await session.scalars(
                select(TelegramSubscription).where(
                    TelegramSubscription.user_id == rule.user_id,
                    TelegramSubscription.is_active.is_(True),
                )
            )
        )
        for sub in subs:
            ok, err = await send_telegram_message(
                settings.telegram_bot_token,
                sub.chat_id,
                message,
                enabled=settings.telegram_enabled,
            )
            session.add(
                AlertDelivery(
                    rule_id=rule.id,
                    channel_id=channel.id,
                    subscription_id=sub.id,
                    status="SENT" if ok else "FAILED",
                    message_preview=message[:240],
                    error_message=redact_text(err) if err else None,
                    sent_at=now,
                )
            )
            if ok:
                rule.last_triggered_at = now
                sub.last_notified_at = now
                dispatched += 1

    await session.commit()
    return dispatched
