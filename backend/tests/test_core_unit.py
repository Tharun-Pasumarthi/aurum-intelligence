"""Unit tests for Pydantic Settings, structured JSON logging, and provider/channel status."""

import json
import logging
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.logging import StructuredJsonFormatter, request_id_ctx
from app.db.session import check_database_health
from app.services.sources import get_sources_status, is_provider_configured


def test_settings_cors_timeframes_and_provider_env_loading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TWELVEDATA_API_KEY", raising=False)
    monkeypatch.delenv("ALPHAVANTAGE_API_KEY", raising=False)
    monkeypatch.delenv("KITE_API_KEY", raising=False)
    monkeypatch.delenv("KITE_ACCESS_TOKEN", raising=False)

    s = Settings(_env_file=None)
    assert "http://localhost:5173" in s.cors_origin_list
    assert s.has_intl_market_provider() is False
    assert s.has_india_market_provider() is False
    assert s.supported_timeframes_for_market("INTL") == []

    monkeypatch.setenv("ALPHAVANTAGE_API_KEY", "secret-av-key")
    s_av = Settings(_env_file=None)
    assert s_av.has_intl_market_provider() is True
    assert s_av.supported_timeframes_for_market("INTL") == ["1d", "1mo", "1w"]

    monkeypatch.setenv("KITE_API_KEY", "secret-kite-key")
    monkeypatch.setenv("KITE_ACCESS_TOKEN", "secret-kite-token")
    s_configured = Settings(_env_file=None)
    assert s_configured.has_india_market_provider() is True
    assert is_provider_configured("alphavantage", s_configured) is True
    assert is_provider_configured("kite_mcx", s_configured) is True


def test_structured_json_formatter_outputs_valid_json() -> None:
    formatter = StructuredJsonFormatter()
    token = request_id_ctx.set("req-123")
    try:
        record = logging.LogRecord(
            name="aurum.http",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="HTTP request completed",
            args=(),
            exc_info=None,
        )
        record.method = "GET"
        record.path = "/api/v1/health"
        record.status_code = 200
        record.duration_ms = 1.25
        rendered = formatter.format(record)
    finally:
        request_id_ctx.reset(token)

    parsed = json.loads(rendered)
    assert parsed["level"] == "INFO"
    assert parsed["request_id"] == "req-123"
    assert parsed["method"] == "GET"
    assert parsed["path"] == "/api/v1/health"
    assert parsed["status_code"] == 200
    assert parsed["duration_ms"] == 1.25


@pytest.mark.asyncio
async def test_sources_and_notification_channels_separated() -> None:
    ok, err = await check_database_health(None)
    assert ok is False
    assert err is not None

    settings = Settings(_env_file=None, alphavantage_api_key="super-secret-value")
    status_payload = await get_sources_status(None, settings)
    serialized = json.dumps(status_payload, default=str)
    assert "super-secret-value" not in serialized

    categories = {item["category"] for item in status_payload["sources"]}  # type: ignore[index]
    assert "ALERTS" not in categories
    assert categories == {"MARKET", "MACRO", "NEWS", "FX"}

    channels = {
        item["code"]: item
        for item in status_payload["notification_channels"]  # type: ignore[index]
    }
    assert "telegram" in channels
    assert channels["telegram"]["channel_type"] == "TELEGRAM"
    assert channels["telegram"]["status"] == "not_connected"


def test_frontend_never_references_supabase_service_role() -> None:
    frontend_src = Path(__file__).resolve().parents[2] / "frontend" / "src"
    for ts_file in frontend_src.rglob("*"):
        if ts_file.is_file() and ts_file.suffix in {".ts", ".tsx", ".js"}:
            content = ts_file.read_text(encoding="utf-8")
            assert "service_role" not in content.lower()
            assert "SUPABASE_SERVICE_ROLE" not in content
