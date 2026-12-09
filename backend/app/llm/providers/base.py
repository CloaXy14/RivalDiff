"""Provider adapter interfaces, shared token/response types, and typed errors."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict

from app.llm.schemas import ChatMessage, TokensSource, TokenUsage

__all__ = [
    "AuthError",
    "LLMProviderAdapter",
    "ProviderError",
    "ProviderResponse",
    "RateLimitedError",
    "ReplayUnavailableError",
    "TimeoutOrServerError",
    "TokenUsage",
    "TokensSource",
]


class ProviderResponse(BaseModel):
    """Normalized completion response from any free-tier or replay provider."""

    model_config = ConfigDict(extra="forbid")

    text: str
    usage: TokenUsage
    http_status: int = 200
    latency_ms: int = 0
    remaining_tokens: int | None = None


class ProviderError(Exception):
    """Base exception for provider transport or API failures."""

    def __init__(self, message: str, *, http_status: int | None = None) -> None:
        super().__init__(message)
        self.http_status = http_status


class RateLimitedError(ProviderError):
    """Raised on HTTP 429 or Gemini RESOURCE_EXHAUSTED (or chaos injection)."""

    def __init__(
        self,
        message: str = "Rate limited",
        *,
        retry_after: float | None = None,
        http_status: int | None = 429,
        chaos_injected: bool = False,
    ) -> None:
        super().__init__(message, http_status=http_status)
        self.retry_after = retry_after
        self.chaos_injected = chaos_injected


class TimeoutOrServerError(ProviderError):
    """Raised on request timeout, connection failure, or HTTP 5xx."""


class AuthError(ProviderError):
    """Raised on HTTP 401/403 (bad or unauthorized API key)."""


class ReplayUnavailableError(ProviderError):
    """Raised when a replay fixture is missing or malformed."""


class LLMProviderAdapter(Protocol):
    """Protocol implemented by provider adapters."""

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        max_tokens: int,
    ) -> ProviderResponse:
        """Execute a single completion request."""
        ...
