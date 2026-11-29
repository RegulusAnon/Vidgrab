"""Tiny thread-safe sliding-window rate limiter (in memory, per key)."""

from __future__ import annotations

import math
import threading
import time
from collections import deque


class RateLimiter:
    """Allow at most ``limit`` hits per ``window`` seconds for each key.

    ``limit = 0`` disables the limiter.
    """

    def __init__(self, limit: int, window: int) -> None:
        self.limit = limit
        self.window = window
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_prune = time.monotonic()

    def hit(self, key: str, cost: int = 1, now: float | None = None) -> tuple[bool, int]:
        """Register ``cost`` hits for ``key``. Returns ``(allowed, retry_after_seconds)``."""
        if self.limit <= 0:
            return True, 0
        now = time.monotonic() if now is None else now
        with self._lock:
            self._maybe_prune(now)
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) + cost > self.limit:
                oldest = hits[0] if hits else now
                return False, max(1, math.ceil(oldest + self.window - now))
            hits.extend([now] * cost)
            return True, 0

    def _maybe_prune(self, now: float) -> None:
        if now - self._last_prune < 60:
            return
        self._last_prune = now
        for key in [k for k, v in self._hits.items() if not v or v[-1] <= now - self.window]:
            del self._hits[key]
