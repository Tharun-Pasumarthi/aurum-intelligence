"""Abstract adapter contracts for International, FX, IBJA, and MCX data providers."""

from abc import ABC, abstractmethod
from datetime import date

from app.market_data.exceptions import ProviderNotConfiguredError
from app.market_data.schemas import FXRateObservationDTO, MarketObservationDTO


class BullionMarketAdapter(ABC):
    """Abstract provider interface for precious-metal spot and historical series."""

    source_code: str
    supported_timeframes: tuple[str, ...] = ()

    @abstractmethod
    async def fetch_spot(self, metal: str) -> MarketObservationDTO:
        """Fetch latest spot quote for GOLD or SILVER."""

    @abstractmethod
    async def fetch_historical(
        self, metal: str, interval: str = "daily", limit: int = 100
    ) -> list[MarketObservationDTO]:
        """Fetch historical prices for GOLD or SILVER where supported by provider access."""


class FXRateAdapter(ABC):
    """Abstract provider interface for currency exchange rates (e.g. USD/INR)."""

    source_code: str
    frequency: str = "DAILY"
    supported_timeframes: tuple[str, ...] = ("1d",)

    @abstractmethod
    async def fetch_latest_rate(
        self, base: str = "USD", quote: str = "INR"
    ) -> FXRateObservationDTO:
        """Fetch latest published reference exchange rate."""

    @abstractmethod
    async def fetch_historical_rates(
        self,
        start_date: date,
        end_date: date,
        base: str = "USD",
        quote: str = "INR",
    ) -> list[FXRateObservationDTO]:
        """Fetch historical reference exchange rates over [start_date, end_date]."""


class IBJAAdapter(ABC):
    """Interface for India Bullion and Jewellers Association (IBJA) reference rates.

    IBJA publishes AM/PM domestic benchmark bullion rates (INR per 10g for 999/995 gold
    and INR per 1kg for 999 silver). Requires an authorized IBJA feed or licensed parser.
    """

    source_code: str = "ibja"
    supported_timeframes: tuple[str, ...] = ("1d",)

    @abstractmethod
    async def fetch_daily_reference_rates(
        self, metal: str, purity: str = "999"
    ) -> list[MarketObservationDTO]:
        """Fetch authorized IBJA daily reference rates."""


class MCXAdapter(ABC):
    """Interface for Multi Commodity Exchange of India (MCX) futures/spot data.

    Real-time MCX market coverage is NOT available without an authorized Indian broker
    API (e.g., Zerodha Kite Connect, Dhan, Upstox) or licensed exchange vendor feed.
    """

    source_code: str = "kite_mcx"
    supported_timeframes: tuple[str, ...] = ("1m", "5m", "15m", "1h", "1d")

    @abstractmethod
    async def fetch_contract_candles(
        self, contract_symbol: str, interval: str = "1h", limit: int = 100
    ) -> list[MarketObservationDTO]:
        """Fetch authorized MCX contract OHLCV candles."""


class UnconfiguredIBJAAdapter(IBJAAdapter):
    """Explicit placeholder failing closed when no authorized IBJA provider is configured."""

    async def fetch_daily_reference_rates(
        self, metal: str, purity: str = "999"
    ) -> list[MarketObservationDTO]:
        raise ProviderNotConfiguredError(
            "IBJA reference feed is not configured. Connect an authorized IBJA data source "
            "before collecting domestic benchmark spot rates."
        )


class UnconfiguredMCXAdapter(MCXAdapter):
    """Explicit placeholder failing closed when no authorized MCX provider is configured."""

    async def fetch_contract_candles(
        self, contract_symbol: str, interval: str = "1h", limit: int = 100
    ) -> list[MarketObservationDTO]:
        raise ProviderNotConfiguredError(
            "MCX real-time/historical coverage requires an authorized broker or licensed "
            "exchange data provider (e.g. KITE_API_KEY + KITE_ACCESS_TOKEN)."
        )
