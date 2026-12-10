"""Frankfurter v2 API adapter for daily ECB reference USD/INR exchange rates."""

from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

import httpx

from app.market_data.adapters.base import FXRateAdapter
from app.market_data.exceptions import (
    ProviderRateLimitError,
    ProviderUpstreamError,
    ProviderValidationError,
)
from app.market_data.schemas import FXRateObservationDTO

FRANKFURTER_V2_BASE_URL = "https://api.frankfurter.dev/v2"


def _parse_rate_decimal(raw: object) -> Decimal:
    try:
        val = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ProviderValidationError(f"Invalid FX rate decimal: {raw!r}") from exc
    if val <= 0:
        raise ProviderValidationError(f"FX rate must be positive, got {val}")
    return val


def _date_to_ecb_utc(obs_date: date) -> datetime:
    # ECB reference rates are published ~16:00 CET (~15:00 UTC), strictly daily reference
    return datetime(obs_date.year, obs_date.month, obs_date.day, 15, 0, tzinfo=UTC)


class FrankfurterFXAdapter(FXRateAdapter):
    """Frankfurter v2 (https://api.frankfurter.dev/v2) daily reference FX client.

    Frankfurter provides daily ECB reference rates only (not intraday market ticks).
    """

    source_code = "frankfurter"
    frequency = "DAILY"
    supported_timeframes = ("1d",)

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._client = client
        self._timeout = timeout_seconds

    async def _get_json(self, path: str, params: dict[str, str]) -> tuple[object, int]:
        url = f"{FRANKFURTER_V2_BASE_URL}{path}"
        try:
            if self._client is not None:
                resp = await self._client.get(url, params=params)
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise ProviderUpstreamError(f"Frankfurter v2 request failed: {exc}") from exc

        if resp.status_code == 429:
            raise ProviderRateLimitError("Frankfurter v2 HTTP 429 rate limit exceeded.")
        if resp.status_code >= 400:
            raise ProviderUpstreamError(
                f"Frankfurter v2 returned HTTP {resp.status_code}",
                http_status=resp.status_code,
            )

        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderUpstreamError(
                "Frankfurter v2 returned non-JSON response", http_status=resp.status_code
            ) from exc

        if not isinstance(payload, (dict, list)):
            raise ProviderValidationError("Expected JSON object or array from Frankfurter v2")
        return payload, resp.status_code

    def _parse_v2_row(
        self,
        row: object,
        expected_base: str,
        expected_quote: str,
        fetch_ts: datetime,
        endpoint: str,
        status_code: int,
    ) -> FXRateObservationDTO:
        if not isinstance(row, dict):
            raise ProviderValidationError("Frankfurter v2 record must be a JSON object")

        raw_date = row.get("date")
        row_base = str(row.get("base", "")).strip().upper()
        row_quote = str(row.get("quote", "")).strip().upper()
        raw_rate = row.get("rate")

        if (
            not isinstance(raw_date, str)
            or row_base != expected_base
            or row_quote != expected_quote
        ):
            raise ProviderValidationError(
                f"Frankfurter v2 record mismatch or missing fields for "
                f"{expected_base}/{expected_quote}."
            )

        try:
            obs_date = date.fromisoformat(raw_date)
        except ValueError as exc:
            raise ProviderValidationError(f"Invalid Frankfurter v2 date: {raw_date!r}") from exc

        rate_val = _parse_rate_decimal(raw_rate)
        return FXRateObservationDTO(
            base_currency=expected_base,
            quote_currency=expected_quote,
            observation_date=obs_date,
            observation_timestamp=_date_to_ecb_utc(obs_date),
            fetch_timestamp=fetch_ts,
            rate=rate_val,
            source_code=self.source_code,
            raw_provenance={
                "endpoint": endpoint,
                "frequency": self.frequency,
                "http_status": status_code,
                "raw_record": row,
            },
        )

    async def fetch_latest_rate(
        self, base: str = "USD", quote: str = "INR"
    ) -> FXRateObservationDTO:
        base_code = base.strip().upper()
        quote_code = quote.strip().upper()
        fetch_ts = datetime.now(UTC)

        payload, status_code = await self._get_json(
            "/rates", {"base": base_code, "quotes": quote_code}
        )

        if isinstance(payload, list):
            if not payload:
                raise ProviderValidationError("Frankfurter v2 /rates returned empty list.")
            record = payload[-1]
        else:
            record = payload

        return self._parse_v2_row(record, base_code, quote_code, fetch_ts, "/v2/rates", status_code)

    async def fetch_historical_rates(
        self,
        start_date: date,
        end_date: date,
        base: str = "USD",
        quote: str = "INR",
    ) -> list[FXRateObservationDTO]:
        if end_date < start_date:
            raise ProviderValidationError("end_date must be on or after start_date")

        base_code = base.strip().upper()
        quote_code = quote.strip().upper()
        fetch_ts = datetime.now(UTC)

        payload, status_code = await self._get_json(
            "/rates",
            {
                "base": base_code,
                "quotes": quote_code,
                "from": start_date.isoformat(),
                "to": end_date.isoformat(),
            },
        )

        if not isinstance(payload, list) or not payload:
            raise ProviderValidationError(
                f"Frankfurter v2 /rates returned no records for {start_date}..{end_date}."
            )

        results = [
            self._parse_v2_row(
                row,
                base_code,
                quote_code,
                fetch_ts,
                f"/v2/rates?from={start_date.isoformat()}&to={end_date.isoformat()}",
                status_code,
            )
            for row in payload
        ]
        results.sort(key=lambda r: r.observation_date)
        return results
