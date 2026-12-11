"""Provider and notification channel connection status inspection."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import DataSource, NotificationChannel, SourceFetchLog


@dataclass(frozen=True, slots=True)
class ProviderSpec:
    """Static definition of supported ingestion providers (MARKET, MACRO, NEWS, FX)."""

    code: str
    name: str
    category: str
    required_env_vars: tuple[str, ...]
    supported_timeframes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChannelSpec:
    """Static definition of outbound notification channels (separate from data_sources)."""

    code: str
    name: str
    channel_type: str
    required_env_vars: tuple[str, ...]


PROVIDER_SPECS: tuple[ProviderSpec, ...] = (
    ProviderSpec(
        "alphavantage",
        "Alpha Vantage (Intl Gold/Silver)",
        "MARKET",
        ("ALPHAVANTAGE_API_KEY",),
        ("1d", "1w", "1mo"),
    ),
    ProviderSpec(
        "twelvedata",
        "Twelve Data (Intl Bullion)",
        "MARKET",
        ("TWELVEDATA_API_KEY",),
        ("15m", "1h", "1d"),
    ),
    ProviderSpec("frankfurter", "Frankfurter FX v2 (USD/INR Daily)", "FX", (), ("1d",)),
    ProviderSpec(
        "ibja",
        "IBJA Domestic Spot Reference",
        "MARKET",
        ("IBJA_AUTHORIZED_FEED",),
        ("1d",),
    ),
    ProviderSpec(
        "kite_mcx",
        "MCX Authorized Broker Feed (Kite)",
        "MARKET",
        ("KITE_API_KEY", "KITE_ACCESS_TOKEN"),
        ("1m", "5m", "15m", "1h", "1d"),
    ),
    ProviderSpec("fred", "Federal Reserve Economic Data (FRED)", "MACRO", ("FRED_API_KEY",)),
    ProviderSpec("rbi", "Reserve Bank of India (RBI)", "MACRO", ()),
    ProviderSpec("news_api", "Financial News API", "NEWS", ("NEWS_API_KEY",)),
)

CHANNEL_SPECS: tuple[ChannelSpec, ...] = (
    ChannelSpec("telegram", "Telegram Bot API", "TELEGRAM", ("TELEGRAM_BOT_TOKEN",)),
)


def is_provider_configured(code: str, settings: Settings) -> bool:
    """Check whether required credentials for a provider or channel exist in env settings."""
    checks = {
        "twelvedata": bool(settings.twelvedata_api_key.strip()),
        "alphavantage": bool(settings.alphavantage_api_key.strip()),
        "frankfurter": True,  # Open ECB v2 daily reference API requiring no API key
        "ibja": False,  # Requires explicit authorized IBJA feed integration
        "kite_mcx": bool(settings.kite_api_key.strip() and settings.kite_access_token.strip()),
        "fred": bool(settings.fred_api_key.strip()),
        "rbi": False,  # Requires explicit RBI ingestion adapter setup
        "news_api": bool(settings.news_api_key.strip()),
        "telegram": bool(settings.telegram_bot_token.strip()),
    }
    return checks.get(code, False)


async def get_sources_status(session: AsyncSession | None, settings: Settings) -> dict[str, object]:
    """Return honest status for ingestion data_sources and separate notification_channels."""
    db_sources_by_code: dict[str, DataSource] = {}
    db_channels_by_code: dict[str, NotificationChannel] = {}
    latest_log_by_source: dict[object, SourceFetchLog] = {}

    if session is not None:
        try:
            db_sources = list(await session.scalars(select(DataSource)))
            db_sources_by_code = {s.code: s for s in db_sources}

            db_channels = list(await session.scalars(select(NotificationChannel)))
            db_channels_by_code = {c.code: c for c in db_channels}

            logs = list(
                await session.scalars(
                    select(SourceFetchLog).order_by(SourceFetchLog.started_at.desc()).limit(200)
                )
            )
            for log in logs:
                if log.source_id and log.source_id not in latest_log_by_source:
                    latest_log_by_source[log.source_id] = log
        except Exception:
            db_sources_by_code = {}
            db_channels_by_code = {}
            latest_log_by_source = {}

    items: list[dict[str, object]] = []
    connected_count = 0

    for spec in PROVIDER_SPECS:
        configured = is_provider_configured(spec.code, settings)
        db_src = db_sources_by_code.get(spec.code)
        last_log = latest_log_by_source.get(db_src.id) if db_src else None

        if not configured:
            status_val = "not_connected"
            missing = ", ".join(spec.required_env_vars) if spec.required_env_vars else "adapter"
            msg = f"Not connected: missing backend environment configuration ({missing})."
        elif last_log and last_log.status == "SUCCESS":
            status_val = "connected"
            connected_count += 1
            msg = "Credentials configured and latest fetch succeeded."
        elif last_log and last_log.status == "FAILED":
            status_val = "error"
            msg = f"Latest fetch failed: {last_log.error_message or 'unknown error'}"
        else:
            status_val = "configured"
            connected_count += 1
            msg = "Credentials configured; awaiting initial ingestion run."

        items.append(
            {
                "code": spec.code,
                "name": spec.name,
                "category": spec.category,
                "is_configured": configured,
                "status": status_val,
                "required_env_vars": list(spec.required_env_vars),
                "supported_timeframes": list(spec.supported_timeframes),
                "trust_tier": db_src.trust_tier if db_src else None,
                "is_verified": db_src.is_verified if db_src else None,
                "last_fetch_at": last_log.started_at if last_log else None,
                "last_fetch_status": last_log.status if last_log else None,
                "message": msg,
            }
        )

    channel_items: list[dict[str, object]] = []
    for ch in CHANNEL_SPECS:
        configured = is_provider_configured(ch.code, settings)
        db_ch = db_channels_by_code.get(ch.code)
        channel_items.append(
            {
                "code": ch.code,
                "name": ch.name,
                "channel_type": ch.channel_type,
                "is_configured": configured,
                "is_enabled": db_ch.is_enabled if db_ch else configured,
                "status": "configured" if configured else "not_connected",
                "required_env_vars": list(ch.required_env_vars),
                "message": (
                    "Outbound notification channel configured."
                    if configured
                    else f"Not connected: missing {', '.join(ch.required_env_vars)}."
                ),
            }
        )

    overall = "ok" if connected_count > 0 else "not_connected"
    return {
        "status": overall,
        "connected_sources": connected_count,
        "total_sources": len(items),
        "sources": items,
        "notification_channels": channel_items,
    }
