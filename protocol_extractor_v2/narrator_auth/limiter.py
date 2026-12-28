"""Brute-force guard for sign-in: N failures per key inside a sliding window (in memory)."""
from __future__ import annotations

import threading
import time


class LoginLimiter:
    def __init__(self, max_failures: int = 5, window_s: float = 900.0):
        self.max_failures = max_failures
        self.window_s = window_s
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def blocked(self, keys: list[str]) -> int:
        """Seconds until sign-in is allowed again for the most-blocked key; 0 when free."""
        now = time.monotonic()
        wait = 0.0
        with self._lock:
            for k in keys:
                hits = [t for t in self._hits.get(k, []) if now - t < self.window_s]
                self._hits[k] = hits
                if len(hits) >= self.max_failures:
                    wait = max(wait, self.window_s - (now - hits[-self.max_failures]))
        return int(wait) + (1 if wait > 0 else 0)

    def failed(self, keys: list[str]) -> None:
        now = time.monotonic()
        with self._lock:
            for k in keys:
                self._hits.setdefault(k, []).append(now)

    def reset(self, keys: list[str]) -> None:
        with self._lock:
            for k in keys:
                self._hits.pop(k, None)


LIMITER = LoginLimiter()                                  # per username: 5 per 15 min
IP_LIMITER = LoginLimiter(max_failures=50, window_s=900.0)  # per address: a much higher cap (office NAT)
