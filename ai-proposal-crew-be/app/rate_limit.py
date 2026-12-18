import time
from collections import deque
from threading import Lock


class SlidingWindowLimiter:
    """In-memory failure counter for one API process.

    Keys with no attempts left in the window are deleted, and the number of keys is capped,
    so random emails or addresses cannot grow memory without bound.
    """

    def __init__(self, max_attempts: int, window_seconds: int, max_keys: int = 50_000):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._attempts: dict[str, deque[float]] = {}
        self._lock = Lock()

    def __len__(self) -> int:
        return len(self._attempts)

    def _expire(self, attempts: deque[float], now: float) -> None:
        while attempts and now - attempts[0] >= self.window_seconds:
            attempts.popleft()

    def _sweep(self, now: float) -> None:
        for key in list(self._attempts):
            attempts = self._attempts[key]
            self._expire(attempts, now)
            if not attempts:
                del self._attempts[key]
        # Still full: drop the keys whose latest failure is oldest, leaving room for one more.
        overflow = len(self._attempts) - self.max_keys + 1
        if overflow > 0:
            oldest = sorted(self._attempts, key=lambda key: self._attempts[key][-1])[:overflow]
            for key in oldest:
                del self._attempts[key]

    def retry_after(self, key: str) -> int:
        """Seconds until another attempt is allowed, or 0 if allowed now."""
        now = time.monotonic()
        with self._lock:
            attempts = self._attempts.get(key)
            if attempts is None:
                return 0
            self._expire(attempts, now)
            if not attempts:
                del self._attempts[key]
                return 0
            if len(attempts) < self.max_attempts:
                return 0
            return max(1, int(self.window_seconds - (now - attempts[0])) + 1)

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            attempts = self._attempts.get(key)
            if attempts is None:
                if len(self._attempts) >= self.max_keys:
                    self._sweep(now)
                attempts = self._attempts[key] = deque()
            self._expire(attempts, now)
            attempts.append(now)
            # Only the newest max_attempts timestamps matter.
            while len(attempts) > self.max_attempts:
                attempts.popleft()

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._attempts.clear()
            else:
                self._attempts.pop(key, None)
