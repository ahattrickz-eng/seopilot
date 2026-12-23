"""Sliding-window in-memory rate limiter for public and API-key endpoints."""

from collections import deque
import threading
import time

from fastapi import HTTPException, status


class SlidingWindowRateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def check(self, key: str, max_requests: int, window_seconds: int) -> dict:
        """Record a hit and raise 429 if the caller exceeds max_requests within window_seconds."""
        now = time.monotonic()
        cutoff = now - window_seconds

        with self._lock:
            dq = self._buckets.get(key)
            if dq is None:
                dq = deque()
                self._buckets[key] = dq

            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - dq[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        f"Rate limit exceeded ({max_requests} requests per {window_seconds}s). "
                        f"Please retry after {retry_after} seconds."
                    ),
                    headers={"Retry-After": str(retry_after)},
                )

            dq.append(now)
            return {
                "limit": max_requests,
                "remaining": max(0, max_requests - len(dq)),
                "window_seconds": window_seconds,
            }

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()
