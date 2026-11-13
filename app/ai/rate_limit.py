"""Bounded in-process rate limiting for outbound AI calls."""

from collections import deque
from threading import Lock
from time import monotonic, sleep


class RateLimiter:
    """Allow at most a fixed number of calls in a rolling time window."""

    def __init__(self, maximum_calls: int, window_seconds: float = 60.0) -> None:
        if maximum_calls <= 0 or window_seconds <= 0:
            raise ValueError("rate-limit values must be positive")
        self._maximum_calls = maximum_calls
        self._window_seconds = window_seconds
        self._calls: deque[float] = deque()
        self._lock = Lock()

    def acquire(self) -> None:
        """Block until the next call is permitted."""
        while True:
            with self._lock:
                now = monotonic()
                while self._calls and now - self._calls[0] >= self._window_seconds:
                    self._calls.popleft()
                if len(self._calls) < self._maximum_calls:
                    self._calls.append(now)
                    return
                wait_seconds = self._window_seconds - (now - self._calls[0])
            sleep(wait_seconds)
