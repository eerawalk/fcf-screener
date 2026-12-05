"""Small JSON HTTP helper with retries. Stdlib only."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any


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
