"""Alpha Vantage adapter for international Gold and Silver spot & historical series."""

from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

import httpx

from app.market_data.adapters.base import BullionMarketAdapter
from app.market_data.exceptions import (
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderUpstreamError,
    ProviderValidationError,
)
from app.market_data.schemas import MarketObservationDTO

ALPHAVANTAGE_BASE_URL = "https://www.alphavantage.co/query"

METAL_TO_AV_SYMBOL = {
    "GOLD": ("GOLD", "XAUUSD"),
    "SILVER": ("SILVER", "XAGUSD"),
}

INTERVAL_TO_TIMEFRAME = {
    "daily": "1d",
    "weekly": "1w",
    "monthly": "1mo",
}


def _parse_decimal(raw: object, field_name: str) -> Decimal:
    if raw is None or str(raw).strip() in ("", ".", "null", "None"):
        raise ProviderValidationError(f"Missing or empty numeric field: {field_name}")
    try:
        val = Decimal(str(raw).strip())
    except InvalidOperation as exc:
        raise ProviderValidationError(f"Invalid decimal for {field_name}: {raw!r}") from exc
    if val <= 0:
        raise ProviderValidationError(f"{field_name} must be positive, got {val}")
    return val


def _parse_av_timestamp(raw: object) -> datetime:
    if raw is None:
        raise ProviderValidationError("Missing timestamp in Alpha Vantage response")
    text = str(raw).strip()
    try:
        if len(text) == 10 and text[4] == "-" and text[7] == "-":
            d = date.fromisoformat(text)
            # Daily settlement reference timestamp at 21:00 UTC
            return datetime(d.year, d.month, d.day, 21, 0, tzinfo=UTC)
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except ValueError as exc:
        raise ProviderValidationError(f"Invalid Alpha Vantage timestamp: {raw!r}") from exc


class AlphaVantageBullionAdapter(BullionMarketAdapter):
    """Official Alpha Vantage commodity endpoints (GOLD_SILVER_SPOT / GOLD_SILVER_HISTORY)."""

    source_code = "alphavantage"
    supported_timeframes = ("1d", "1w", "1mo")

    def __init__(
        self,
        api_key: str,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._api_key = api_key.strip()
        self._client = client
        self._timeout = timeout_seconds

    def _require_key(self) -> str:
        if not self._api_key:
            raise ProviderNotConfiguredError(
                "ALPHAVANTAGE_API_KEY is not configured in backend environment variables."
            )
        return self._api_key

    async def _request(self, params: dict[str, str]) -> tuple[dict[str, object], int]:
        api_key = self._require_key()
        query = {**params, "apikey": api_key}

        try:
            if self._client is not None:
                resp = await self._client.get(ALPHAVANTAGE_BASE_URL, params=query)
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.get(ALPHAVANTAGE_BASE_URL, params=query)
        except httpx.HTTPError as exc:
            raise ProviderUpstreamError(f"Alpha Vantage request failed: {exc}") from exc

        if resp.status_code == 429:
            raise ProviderRateLimitError("Alpha Vantage HTTP 429 rate limit exceeded.")
        if resp.status_code >= 400:
            raise ProviderUpstreamError(
                f"Alpha Vantage returned HTTP {resp.status_code}",
                http_status=resp.status_code,
            )

        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderUpstreamError(
                "Alpha Vantage returned non-JSON response", http_status=resp.status_code
            ) from exc

        if not isinstance(payload, dict):
            raise ProviderValidationError("Expected JSON object from Alpha Vantage")

        if "Note" in payload or "Information" in payload:
            msg = str(payload.get("Note") or payload.get("Information"))
            raise ProviderRateLimitError(f"Alpha Vantage rate limit/quota notice: {msg}")
        if "Error Message" in payload:
            raise ProviderUpstreamError(
                f"Alpha Vantage error: {payload['Error Message']}",
                http_status=resp.status_code,
            )

        return payload, resp.status_code

    async def fetch_spot(self, metal: str) -> MarketObservationDTO:
        metal_key = metal.upper()
        if metal_key not in METAL_TO_AV_SYMBOL:
            raise ProviderValidationError(f"Unsupported metal for Alpha Vantage: {metal}")
        av_sym, canonical_sym = METAL_TO_AV_SYMBOL[metal_key]
        fetch_ts = datetime.now(UTC)

        payload, status_code = await self._request(
            {"function": "GOLD_SILVER_SPOT", "symbol": av_sym}
        )

        record = payload
        if isinstance(payload.get("data"), list) and payload["data"]:
            first = payload["data"][0]
            if isinstance(first, dict):
                record = first

        raw_price = record.get("price") or record.get("value") or record.get("close")
        price = _parse_decimal(raw_price, "price")
        raw_ts = record.get("timestamp") or record.get("date") or fetch_ts.isoformat()
        obs_ts = _parse_av_timestamp(raw_ts)

        return MarketObservationDTO(
            symbol=canonical_sym,
            metal=metal_key,
            timeframe="spot",
            observation_timestamp=obs_ts,
            fetch_timestamp=fetch_ts,
            open_price=price,
            high_price=price,
            low_price=price,
            close_price=price,
            original_currency="USD",
            original_unit="TROY_OZ",
            source_code=self.source_code,
            raw_provenance={
                "endpoint": "GOLD_SILVER_SPOT",
                "http_status": status_code,
                "payload": payload,
            },
        )

    async def fetch_historical(
        self, metal: str, interval: str = "daily", limit: int = 100
    ) -> list[MarketObservationDTO]:
        metal_key = metal.upper()
        if metal_key not in METAL_TO_AV_SYMBOL:
            raise ProviderValidationError(f"Unsupported metal for Alpha Vantage: {metal}")
        interval_key = interval.lower()
        if interval_key not in INTERVAL_TO_TIMEFRAME:
            raise ProviderValidationError(
                f"Unsupported Alpha Vantage interval: {interval}. Use daily, weekly, or monthly."
            )

        av_sym, canonical_sym = METAL_TO_AV_SYMBOL[metal_key]
        timeframe = INTERVAL_TO_TIMEFRAME[interval_key]
        fetch_ts = datetime.now(UTC)

        payload, status_code = await self._request(
            {
                "function": "GOLD_SILVER_HISTORY",
                "symbol": av_sym,
                "interval": interval_key,
            }
        )

        raw_rows = payload.get("data")
        if not isinstance(raw_rows, list) or not raw_rows:
            raise ProviderValidationError(
                "Alpha Vantage GOLD_SILVER_HISTORY response missing 'data' list."
            )

        unit_hint = str(payload.get("unit", "dollars per troy ounce"))
        observations: list[MarketObservationDTO] = []

        for row in raw_rows:
            if not isinstance(row, dict):
                continue
            raw_val = row.get("price") if row.get("price") is not None else row.get("value")
            if raw_val is None and row.get("close") is None:
                continue
            try:
                close_p = _parse_decimal(
                    raw_val if raw_val is not None else row.get("close"), "price"
                )
                open_p = _parse_decimal(row["open"], "open") if row.get("open") else close_p
                high_p = _parse_decimal(row["high"], "high") if row.get("high") else close_p
                low_p = _parse_decimal(row["low"], "low") if row.get("low") else close_p
                obs_ts = _parse_av_timestamp(row.get("date") or row.get("timestamp"))
            except ProviderValidationError:
                # Skip missing/placeholder holiday entries (e.g. '.') without inventing prices
                continue

            observations.append(
                MarketObservationDTO(
                    symbol=canonical_sym,
                    metal=metal_key,
                    timeframe=timeframe,
                    observation_timestamp=obs_ts,
                    fetch_timestamp=fetch_ts,
                    open_price=open_p,
                    high_price=max(high_p, open_p, close_p, low_p),
                    low_price=min(low_p, open_p, close_p, high_p),
                    close_price=close_p,
                    original_currency="USD",
                    original_unit="TROY_OZ",
                    source_code=self.source_code,
                    raw_provenance={
                        "endpoint": "GOLD_SILVER_HISTORY",
                        "interval": interval_key,
                        "provider_unit": unit_hint,
                        "http_status": status_code,
                        "raw_record": row,
                    },
                )
            )

        if not observations:
            raise ProviderValidationError(
                "No valid historical observations found in Alpha Vantage payload."
            )

        observations.sort(key=lambda o: o.observation_timestamp)
        return observations[-limit:] if limit > 0 else observations
