"""On-disk cache for SEC responses. Standard library only.

Only SEC payloads are cached (ticker map, company facts, submissions):
they change at filing speed, unlike Yahoo prices and split events, which
are always fetched live. A corrupt or expired entry is a cache miss,
never an error.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Callable

DEFAULT_CACHE_DIR = Path.home() / ".cache" / "fcf-screener"
DEFAULT_TTL_HOURS = 24.0


def is_sec_url(url: str) -> bool:
    return "sec.gov" in url


class DiskCache:
    """JSON payload cache keyed by URL hash, with a TTL in seconds."""

    def __init__(
        self,
        directory: Path,
        ttl_seconds: float,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.directory = Path(directory)
        self.ttl_seconds = ttl_seconds
        self.clock = clock

    def _path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.directory / f"{digest}.json"

    def get(self, url: str) -> Any | None:
        try:
            entry = json.loads(self._path(url).read_text(encoding="utf-8"))
            fetched_at = float(entry["fetched_at"])
            payload = entry["payload"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if self.clock() - fetched_at > self.ttl_seconds:
            return None
        return payload

    def put(self, url: str, payload: Any) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self._path(url)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    {"fetched_at": self.clock(), "url": url, "payload": payload}
                ),
                encoding="utf-8",
            )
            os.replace(tmp, path)
        except OSError:
            # A read-only cache directory must not break the screening run.
            pass


def cached_getter(get_json: Callable[..., Any], cache: DiskCache | None):
    """Wrap a JSON getter so SEC URLs are served from ``cache`` when fresh."""

    def getter(url: str, user_agent: str = "", **kwargs: Any) -> Any:
        if cache is not None and is_sec_url(url):
            hit = cache.get(url)
            if hit is not None:
                return hit
            payload = get_json(url, user_agent=user_agent, **kwargs)
            cache.put(url, payload)
            return payload
        return get_json(url, user_agent=user_agent, **kwargs)

    return getter
