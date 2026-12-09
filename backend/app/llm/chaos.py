"""Demo-only fault injection to showcase automatic 429 provider fallback."""

from __future__ import annotations

from app.llm.providers.base import RateLimitedError


def maybe_inject_chaos(
    provider_id: str,
    *,
    chaos_enabled: bool,
    mode: str,
    attempt_on_provider: int,
) -> None:
    """Inject a simulated Groq HTTP 429 during demo runs when chaos toggle is enabled."""
    if (
        chaos_enabled
        and mode == "demo"
        and provider_id == "groq_gpt_oss_120b"
        and attempt_on_provider == 1
    ):
        raise RateLimitedError(
            "Chaos toggle simulated Groq HTTP 429",
            retry_after=30.0,
            http_status=429,
            chaos_injected=True,
        )
