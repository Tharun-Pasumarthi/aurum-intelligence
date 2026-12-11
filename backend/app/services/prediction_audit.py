"""Pure Decimal error computation for prediction audit resolution."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True, slots=True)
class PredictionErrorMetrics:
    """Calculated error metrics for a resolved prediction."""

    signed_error: Decimal
    absolute_error: Decimal
    percentage_error: Decimal | None
    direction_correct: bool
    within_bounds: bool


def compute_prediction_errors(
    predicted_price: Decimal,
    actual_price: Decimal,
    market_price_at_creation: Decimal,
    lower_bound: Decimal,
    upper_bound: Decimal,
) -> PredictionErrorMetrics:
    """Compute signed, absolute, and percentage errors safely guarding division by zero.

    signed_error = actual_price - predicted_price
    percentage_error = (absolute_error / actual_price) * 100 when actual_price > 0, else None.
    """
    signed_err = (actual_price - predicted_price).quantize(
        Decimal("0.000001"), rounding=ROUND_HALF_UP
    )
    abs_err = abs(signed_err).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)

    pct_err: Decimal | None = None
    if actual_price > Decimal("0"):
        pct_err = ((abs_err / actual_price) * Decimal("100")).quantize(
            Decimal("0.000001"), rounding=ROUND_HALF_UP
        )

    pred_dir = predicted_price >= market_price_at_creation
    actual_dir = actual_price >= market_price_at_creation

    return PredictionErrorMetrics(
        signed_error=signed_err,
        absolute_error=abs_err,
        percentage_error=pct_err,
        direction_correct=(pred_dir == actual_dir),
        within_bounds=(lower_bound <= actual_price <= upper_bound),
    )
