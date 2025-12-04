"""Simple in-memory rate limiting."""

import logging
import time
from collections import defaultdict
from typing import Optional

logger = logging.getLogger(__name__)


class SimpleRateLimiter:
    """Simple in-memory rate limiter using sliding window."""

    def __init__(self, max_requests: int, window_seconds: int):
        """
        Initialize rate limiter.

        Args:
            max_requests: Maximum number of requests allowed
            window_seconds: Time window in seconds
        """
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        # Dict: key -> list of timestamps
        self._requests: dict[str, list[float]] = defaultdict(list)

    def allow(self, key: str) -> bool:
        """
        Check if a request is allowed for the given key.

        Args:
            key: Identifier for rate limiting (e.g., phone number)

        Returns:
            True if request is allowed, False if rate-limited
        """
        now = time.time()
        cutoff = now - self.window_seconds

        # Get existing timestamps for this key
        timestamps = self._requests[key]

        # Remove timestamps older than window
        timestamps[:] = [ts for ts in timestamps if ts > cutoff]

        # Check if limit exceeded
        if len(timestamps) >= self.max_requests:
            return False

        # Add current timestamp
        timestamps.append(now)
        return True

    def reset(self, key: str) -> None:
        """Reset rate limit for a key (for testing/admin)."""
        if key in self._requests:
            del self._requests[key]

    def get_count(self, key: str) -> int:
        """Get current request count for a key (for debugging)."""
        now = time.time()
        cutoff = now - self.window_seconds
        timestamps = self._requests[key]
        timestamps[:] = [ts for ts in timestamps if ts > cutoff]
        return len(timestamps)

