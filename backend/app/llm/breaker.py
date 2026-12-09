"""In-memory per-provider circuit breaker for rate-limit and outage isolation."""

from __future__ import annotations

import time
from collections.abc import Callable


class CircuitBreaker:
    """Tracks per-provider cooldown deadlines using a monotonic clock."""

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock = clock or time.monotonic
        self._open_until: dict[str, float] = {}

    def open(self, provider_id: str, seconds: float) -> None:
        """Open the circuit for provider_id for at least `seconds`."""
        duration = max(1.0, float(seconds))
        deadline = self._clock() + duration
        existing = self._open_until.get(provider_id, 0.0)
        if deadline > existing:
            self._open_until[provider_id] = deadline

    def is_open(self, provider_id: str) -> bool:
        """Return True if provider_id is currently in cooldown."""
        deadline = self._open_until.get(provider_id)
        if deadline is None:
            return False
        if self._clock() >= deadline:
            del self._open_until[provider_id]
            return False
        return True

    def remaining_seconds(self, provider_id: str) -> float:
        """Seconds remaining before provider_id's circuit closes (0.0 if closed)."""
        deadline = self._open_until.get(provider_id)
        if deadline is None:
            return 0.0
        rem = deadline - self._clock()
        if rem <= 0.0:
            del self._open_until[provider_id]
            return 0.0
        return rem

    def shortest_open_seconds(self) -> int | None:
        """Return rounded-up seconds for the soonest-to-close open circuit, if any."""
        now = self._clock()
        active = [dl - now for dl in self._open_until.values() if dl > now]
        if not active:
            return None
        return max(1, int(min(active) + 0.999))

    def status_snapshot(self) -> dict[str, float]:
        """Return remaining seconds for all currently open circuits."""
        snapshot: dict[str, float] = {}
        for pid in list(self._open_until):
            rem = self.remaining_seconds(pid)
            if rem > 0.0:
                snapshot[pid] = round(rem, 2)
        return snapshot

    def reset(self) -> None:
        """Clear all open circuits."""
        self._open_until.clear()
