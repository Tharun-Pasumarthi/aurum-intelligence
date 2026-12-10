"""Market data provider adapters."""

from app.market_data.adapters.alphavantage import AlphaVantageBullionAdapter
from app.market_data.adapters.base import (
    BullionMarketAdapter,
    FXRateAdapter,
    IBJAAdapter,
    MCXAdapter,
    UnconfiguredIBJAAdapter,
    UnconfiguredMCXAdapter,
)
from app.market_data.adapters.frankfurter import FrankfurterFXAdapter

__all__ = [
    "AlphaVantageBullionAdapter",
    "BullionMarketAdapter",
    "FXRateAdapter",
    "FrankfurterFXAdapter",
    "IBJAAdapter",
    "MCXAdapter",
    "UnconfiguredIBJAAdapter",
    "UnconfiguredMCXAdapter",
]
