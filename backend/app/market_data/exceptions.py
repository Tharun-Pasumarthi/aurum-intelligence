"""Typed exceptions for market data and FX collection adapters."""


class ProviderError(Exception):
    """Base error for external market or FX data providers."""


class ProviderNotConfiguredError(ProviderError):
    """Raised when required provider credentials or authorized adapters are missing."""


class ProviderRateLimitError(ProviderError):
    """Raised when an upstream provider signals API rate limiting (HTTP 429 or quota notice)."""


class ProviderUpstreamError(ProviderError):
    """Raised on HTTP transport errors or unexpected upstream provider error responses."""

    def __init__(self, message: str, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


class ProviderValidationError(ProviderError):
    """Raised when an upstream response fails timestamp, currency, unit, or price validation."""
