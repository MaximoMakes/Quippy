"""Injectable monotonic clock for deterministic game timing."""

from __future__ import annotations

import time
from typing import Protocol


class Clock(Protocol):
    def now_ms(self) -> int:
        """Return current monotonic time in milliseconds."""
        ...


class MonotonicClock:
    """Production clock backed by time.monotonic_ns()."""

    def now_ms(self) -> int:
        return time.monotonic_ns() // 1_000_000


class FakeClock:
    """Deterministic clock for unit tests and simulations."""

    def __init__(self, initial_ms: int = 1_000) -> None:
        self._now_ms = initial_ms

    def now_ms(self) -> int:
        return self._now_ms

    def advance(self, delta_ms: int) -> int:
        if delta_ms < 0:
            raise ValueError("Cannot advance FakeClock backwards")
        self._now_ms += delta_ms
        return self._now_ms

    def set_ms(self, value_ms: int) -> None:
        self._now_ms = value_ms
