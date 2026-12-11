"""Macroeconomic data adapters for FRED (US) and unconfigured RBI placeholder."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

import httpx

from app.core.redaction import redact_text
from app.market_data.exceptions import (
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderUpstreamError,
    ProviderValidationError,
)

FRED_SERIES_MAP: dict[str, tuple[str, str]] = {
    "FED_FUNDS": ("DFF", "lin"),
    "US_CPI_YOY": ("CPIAUCSL", "pc1"),
    "US_PCE_YOY": ("PCEPI", "pc1"),
    "US_2Y_YIELD": ("DGS2", "lin"),
    "US_10Y_YIELD": ("DGS10", "lin"),
}


@dataclass(frozen=True, slots=True)
class MacroObservationDTO:
    """Validated macroeconomic observation with explicit release & vintage metadata."""

    series_code: str
    observation_date: date
    released_at: datetime
    vintage_date: date
    value: Decimal
    unit: str
    revision_no: int = 0
    raw_provenance: dict[str, object] = field(default_factory=dict)


class FREDMacroAdapter:
    """Adapter for Federal Reserve Economic Data (FRED) observations API."""

    source_code = "fred"
    base_url = "https://api.stlouisfed.org/fred/series/observations"

    def __init__(
        self,
        api_key: str,
        client: httpx.AsyncClient | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.api_key = api_key.strip()
        self._client = client
        self.timeout = timeout

    async def fetch_series(
        self, series_code: str, unit: str = "PCT", limit: int = 36
    ) -> list[MacroObservationDTO]:
        """Fetch recent validated observations for a supported FRED macro code."""
        if not self.api_key:
            raise ProviderNotConfiguredError(
                "FRED_API_KEY is not configured. Add it to backend environment variables."
            )
        key = series_code.strip().upper()
        if key not in FRED_SERIES_MAP:
            raise ProviderValidationError(f"Unsupported FRED series_code: {series_code}")

        fred_id, units_param = FRED_SERIES_MAP[key]
        params = {
            "series_id": fred_id,
            "api_key": self.api_key,
            "file_type": "json",
            "units": units_param,
            "sort_order": "desc",
            "limit": str(limit),
        }

        owns_client = self._client is None
        client = self._client or httpx.AsyncClient(timeout=self.timeout)
        try:
            resp = await client.get(self.base_url, params=params)
        except httpx.HTTPError as exc:
            raise ProviderUpstreamError(redact_text(f"FRED transport error: {exc}")) from exc
        finally:
            if owns_client:
                await client.aclose()

        if resp.status_code == 429:
            raise ProviderRateLimitError("FRED API rate limit exceeded (HTTP 429).")
        if resp.status_code >= 400:
            raise ProviderUpstreamError(
                redact_text(f"FRED HTTP {resp.status_code}: {resp.text[:200]}"),
                http_status=resp.status_code,
            )

        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderValidationError("Invalid JSON payload returned by FRED.") from exc

        obs_list = payload.get("observations")
        if not isinstance(obs_list, list):
            raise ProviderValidationError("FRED response missing 'observations' list.")

        fetch_ts = datetime.now(UTC)
        results: list[MacroObservationDTO] = []
        for entry in obs_list:
            if not isinstance(entry, dict):
                continue
            raw_val = str(entry.get("value", "")).strip()
            if not raw_val or raw_val == ".":
                continue
            raw_date = str(entry.get("date", "")).strip()
            try:
                obs_date = date.fromisoformat(raw_date)
                val = Decimal(raw_val)
            except (ValueError, InvalidOperation):
                continue

            released_at = datetime(obs_date.year, obs_date.month, obs_date.day, 21, 0, tzinfo=UTC)
            if released_at > fetch_ts:
                released_at = fetch_ts
            results.append(
                MacroObservationDTO(
                    series_code=key,
                    observation_date=obs_date,
                    released_at=released_at,
                    vintage_date=obs_date,
                    value=val,
                    unit=unit,
                    revision_no=0,
                    raw_provenance={
                        "fred_id": fred_id,
                        "date": raw_date,
                        "value": raw_val,
                        "units": units_param,
                    },
                )
            )

        results.sort(key=lambda r: r.observation_date)
        return results


class UnconfiguredRBIMacroAdapter:
    """Placeholder failing closed until an authorized RBI structured API/DBIE feed is configured."""

    source_code = "rbi"

    async def fetch_series(
        self, series_code: str, unit: str = "PCT", limit: int = 24
    ) -> list[MacroObservationDTO]:
        raise ProviderNotConfiguredError(
            f"RBI macro feed for {series_code} requires an authorized DBIE/MOSPI connector."
        )
