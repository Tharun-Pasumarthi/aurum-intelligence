"""Bullion unit and currency normalization preserving original source values."""

from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

TROY_OZ_TO_GRAMS = Decimal("31.1034768")

STANDARD_INDIA_TARGET = {
    "GOLD": (Decimal("10"), "10G"),
    "SILVER": (Decimal("1000"), "1KG"),
}


def normalize_to_indian_standard(
    price: Decimal,
    original_currency: str,
    original_unit: str,
    metal: str,
    usdinr_rate: Decimal | None = None,
) -> tuple[Decimal, str]:
    """Normalize Gold to INR per 10g and Silver to INR per 1kg.

    Preserves Decimal precision; raises ValueError if FX conversion is required without USD/INR.
    """
    if price <= 0:
        raise ValueError(f"Price must be positive, got {price}")

    metal_key = metal.strip().upper()
    if metal_key not in STANDARD_INDIA_TARGET:
        raise ValueError(f"Unsupported metal: {metal}")

    target_grams, target_unit = STANDARD_INDIA_TARGET[metal_key]
    currency = original_currency.strip().upper()
    unit = original_unit.strip().upper()

    if currency == "INR" and unit == target_unit:
        return price.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP), target_unit

    if currency == "INR" and unit == "TROY_OZ":
        converted = (price / TROY_OZ_TO_GRAMS) * target_grams
        return converted.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP), target_unit

    if currency == "USD" and unit == "TROY_OZ":
        if usdinr_rate is None or usdinr_rate <= 0:
            raise ValueError("Positive usdinr_rate is required to normalize USD/oz into INR.")
        converted = (price / TROY_OZ_TO_GRAMS) * target_grams * usdinr_rate
        return converted.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP), target_unit

    raise ValueError(
        f"Unsupported normalization conversion from {currency}/{unit} to INR/{target_unit}"
    )


def is_observation_stale(
    observation_ts: datetime,
    reference_ts: datetime | None = None,
    max_age: timedelta = timedelta(hours=72),
) -> bool:
    """Return True if an observation is older than max_age relative to reference_ts (UTC)."""
    ref = (reference_ts or datetime.now(UTC)).astimezone(UTC)
    obs = (
        observation_ts.replace(tzinfo=UTC)
        if observation_ts.tzinfo is None
        else observation_ts.astimezone(UTC)
    )
    return (ref - obs) > max_age
