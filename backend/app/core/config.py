"""Application configuration loaded strictly from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for the Aurum Intelligence FastAPI backend."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Aurum Intelligence API"
    app_env: str = "development"
    app_version: str = "0.1.0"
    log_level: str = "INFO"

    # Database credentials read strictly from environment variables
    database_url: str = ""
    database_sync_url: str = ""
    db_pool_pre_ping: bool = True
    supabase_pooler_mode: bool = False

    # Supabase Auth JWT verification settings (backend-only; never expose service_role)
    supabase_url: str = ""
    supabase_jwt_audience: str = "authenticated"
    supabase_jwks_url: str = ""

    # CORS origins for React + Vite frontend
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Provider API credentials (environment variables only; never exposed in responses)
    twelvedata_api_key: str = ""
    alphavantage_api_key: str = ""
    kite_api_key: str = ""
    kite_access_token: str = ""
    fred_api_key: str = ""
    news_api_key: str = ""
    telegram_bot_token: str = ""

    # Operational forecasting, NLP & alert settings
    intraday_horizon_hours: int = 4
    model_artifact_dir: str = "./models_cache"
    telegram_enabled: bool = True
    telegram_default_chat_id: str = ""
    finbert_model_name: str = "ProsusAI/finbert"
    finbert_local_only: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def require_database_url(self) -> str:
        """Return async database URL from env or raise an explicit configuration error."""
        if not self.database_url:
            raise RuntimeError(
                "DATABASE_URL environment variable is required and must not be empty."
            )
        return self.database_url

    def require_database_sync_url(self) -> str:
        """Return sync database URL from env or raise an explicit configuration error."""
        if not self.database_sync_url:
            raise RuntimeError(
                "DATABASE_SYNC_URL environment variable is required and must not be empty."
            )
        return self.database_sync_url

    def has_intl_market_provider(self) -> bool:
        """Return True if an international bullion data provider key is configured."""
        return bool(self.twelvedata_api_key.strip() or self.alphavantage_api_key.strip())

    def has_india_market_provider(self) -> bool:
        """Return True if Indian MCX broker/feed credentials are configured."""
        return bool(self.kite_api_key.strip() and self.kite_access_token.strip())

    def supported_timeframes_for_market(self, market: str) -> list[str]:
        """Return timeframes supported by currently configured providers for a market."""
        if market == "INTL":
            tfs: set[str] = set()
            if self.alphavantage_api_key.strip():
                tfs.update({"1d", "1w", "1mo"})
            if self.twelvedata_api_key.strip():
                tfs.update({"15m", "1h", "1d"})
            return sorted(tfs)
        if market == "INDIA":
            if self.has_india_market_provider():
                return ["1m", "5m", "15m", "1h", "1d"]
            return []
        return []


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
