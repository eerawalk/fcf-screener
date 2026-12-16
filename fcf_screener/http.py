"""Small JSON HTTP helper with retries. Stdlib only."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable


class RateLimiter:
    """Minimum-interval limiter: at most ``max_per_second`` acquisitions.

    SEC fair-access rules cap automated traffic at 10 requests/second;
    the default here is 8/second so a watchlist scan stays safely below.
    Clock and sleep are injectable for offline tests.
    """

    def __init__(
        self,
        max_per_second: float = 8.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if max_per_second <= 0:
            raise ValueError("max_per_second must be positive")
        self.min_interval = 1.0 / max_per_second
        self.clock = clock
        self.sleep = sleep
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def acquire(self) -> None:
        with self._lock:
            now = self.clock()
            wait = self._next_allowed - now
            if wait > 0:
                self.sleep(wait)
                now = self.clock()
            self._next_allowed = max(now, self._next_allowed) + self.min_interval


SEC_LIMITER = RateLimiter(max_per_second=8.0)


def get_json(
    url: str,
    user_agent: str,
    opener: urllib.request.OpenerDirector | None = None,
    retries: int = 3,
    timeout: int = 40,
) -> Any:
    """GET a URL and parse the body as JSON.

    Retries on 429/5xx and on transient network errors, with a short backoff.
    """
    if "sec.gov" in url:
        SEC_LIMITER.acquire()
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    opener_fn = opener.open if opener is not None else urllib.request.urlopen
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            with opener_fn(req, timeout=timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise
    raise last_err  # pragma: no cover
