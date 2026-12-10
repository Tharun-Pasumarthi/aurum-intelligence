"""Validated data transfer objects for market data and FX collection."""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal

ALLOWED_UNITS = frozenset({"TROY_OZ", "10G", "1KG", "INR_PER_USD"})


def validate_utc_timestamp(dt: datetime, field_name: str) -> datetime:
    """Ensure timestamp is timezone-aware and normalized to UTC."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware UTC.")
    return dt.astimezone(UTC)


def validate_iso_currency(code: str) -> str:
    """Validate 3-letter ISO-4217 currency code."""
    clean = code.strip().upper()
    if len(clean) != 3 or not clean.isalpha():
        raise ValueError(f"Invalid ISO currency code: {code}")
    return clean


@dataclass(frozen=True, slots=True)
class MarketObservationDTO:
    """Validated OHLCV or spot observation preserving original currency, unit, and provenance."""

    symbol: str
    metal: str
    timeframe: str
    observation_timestamp: datetime
    fetch_timestamp: datetime
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    original_currency: str
    original_unit: str
    source_code: str
    volume: Decimal | None = None
    open_interest: Decimal | None = None
    raw_provenance: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "observation_timestamp",
            validate_utc_timestamp(self.observation_timestamp, "observation_timestamp"),
        )
        object.__setattr__(
            self,
            "fetch_timestamp",
            validate_utc_timestamp(self.fetch_timestamp, "fetch_timestamp"),
        )
        object.__setattr__(self, "original_currency", validate_iso_currency(self.original_currency))
        unit = self.original_unit.strip().upper()
        if unit not in ALLOWED_UNITS:
            raise ValueError(f"Unsupported unit: {self.original_unit}")
        object.__setattr__(self, "original_unit", unit)

        for name in ("open_price", "high_price", "low_price", "close_price"):
            val = getattr(self, name)
            if not isinstance(val, Decimal) or val <= 0:
                raise ValueError(f"{name} must be a positive Decimal, got {val!r}")
        if self.high_price < self.low_price:
            raise ValueError("high_price cannot be less than low_price")


@dataclass(frozen=True, slots=True)
class FXRateObservationDTO:
    """Validated FX exchange rate observation with explicit provenance."""

    base_currency: str
    quote_currency: str
    observation_date: date
    observation_timestamp: datetime
    fetch_timestamp: datetime
    rate: Decimal
    source_code: str
    raw_provenance: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "base_currency", validate_iso_currency(self.base_currency))
        object.__setattr__(self, "quote_currency", validate_iso_currency(self.quote_currency))
        object.__setattr__(
            self,
            "observation_timestamp",
            validate_utc_timestamp(self.observation_timestamp, "observation_timestamp"),
        )
        object.__setattr__(
            self,
            "fetch_timestamp",
            validate_utc_timestamp(self.fetch_timestamp, "fetch_timestamp"),
        )
        if not isinstance(self.rate, Decimal) or self.rate <= 0:
            raise ValueError(f"FX rate must be a positive Decimal, got {self.rate!r}")


@dataclass(frozen=True, slots=True)
class CollectionResult:
    """Summary of a market or FX collection run."""

    source_code: str
    status: str  # SUCCESS | FAILED | NOT_CONNECTED
    records_fetched: int = 0
    records_saved: int = 0
    duplicates_skipped: int = 0
    stale_records: int = 0
    http_status: int | None = None
    error_message: str | None = None
