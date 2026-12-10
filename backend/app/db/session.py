"""Async SQLAlchemy 2.0 engine, session management, and health check."""

from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def reset_db_state() -> None:
    """Clear cached engine and session factory (useful in tests)."""
    global _engine, _session_factory
    _engine = None
    _session_factory = None


def get_engine() -> AsyncEngine:
    """Create or return singleton AsyncEngine using env-provided DATABASE_URL."""
    global _engine
    if _engine is None:
        settings = get_settings()
        db_url = settings.require_database_url()
        connect_args: dict[str, object] = {}
        if db_url.startswith("postgresql+asyncpg") and settings.supabase_pooler_mode:
            connect_args["statement_cache_size"] = 0

        _engine = create_async_engine(
            db_url,
            pool_pre_ping=settings.db_pool_pre_ping,
            connect_args=connect_args,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Create or return singleton async_sessionmaker."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


async def get_db() -> AsyncGenerator[AsyncSession | None, None]:
    """FastAPI dependency yielding an AsyncSession, or None if DB is not configured."""
    settings = get_settings()
    if not settings.database_url:
        yield None
        return
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def check_database_health(session: AsyncSession | None) -> tuple[bool, str | None]:
    """Verify database connectivity without throwing on missing config or unreachable DB."""
    if session is None:
        return False, "DATABASE_URL is not configured."
    try:
        await session.execute(text("SELECT 1"))
        return True, None
    except Exception as exc:
        return False, str(exc)
