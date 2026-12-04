import math
import threading
import time
from collections.abc import Callable

RATE_LIMITER_KEY = "quizapp.rate_limiter"
_MAX_TRACKED_KEYS = 10_000


class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__("rate limit exceeded")
        self.retry_after = retry_after


class FixedWindowRateLimiter:
    """In-process limiter. Counters are per worker, so the effective limit scales with WEB_CONCURRENCY."""

    def __init__(
        self,
        limit: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._windows: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            start, count = self._windows.get(key, (now, 0))
            if now - start >= self._window:
                start, count = now, 0
            if count >= self._limit:
                raise RateLimitExceeded(max(1, math.ceil(start + self._window - now)))
            self._windows[key] = (start, count + 1)
            if len(self._windows) > _MAX_TRACKED_KEYS:
                self._drop_expired(now)

    def _drop_expired(self, now: float) -> None:
        self._windows = {
            key: window for key, window in self._windows.items() if now - window[0] < self._window
        }
