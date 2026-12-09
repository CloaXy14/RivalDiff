"""Per-IP rate limiting utilities using slowapi."""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.settings import Settings


def create_limiter() -> Limiter:
    """Create a slowapi Limiter keyed by client remote IP address."""
    return Limiter(key_func=get_remote_address)


def live_rate_limit_string(settings: Settings) -> str:
    """Return the slowapi rate limit string for shared-key live runs."""
    return f"{settings.live_runs_per_ip_per_hour}/hour"
