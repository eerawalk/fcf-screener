"""Price and split events from Yahoo Finance chart v8."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Callable

from fcf_screener.compute import SplitEvent

YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
YAHOO_UA = "Mozilla/5.0"


JsonGetter = Callable[..., Any]


class YahooError(RuntimeError):
    """Raised when a Yahoo chart response cannot be used."""


def fetch_price(
    symbol: str,
    get_json: JsonGetter,
    user_agent: str = YAHOO_UA,
) -> tuple[float, str | None, str | None]:
    """Return (price, currency, timestamp UTC string)."""
    url = f"{YAHOO_CHART.format(symbol=symbol)}?interval=1d&range=5d"
    payload = get_json(url, user_agent=user_agent)
    try:
        meta = payload["chart"]["result"][0]["meta"]
    except (KeyError, IndexError, TypeError) as exc:
        raise YahooError(f"unexpected chart payload for {symbol}") from exc
    price = meta.get("regularMarketPrice")
    if price is None:
        raise YahooError(f"no regularMarketPrice for {symbol}")
    stamp = None
    if meta.get("regularMarketTime") is not None:
        stamp = datetime.fromtimestamp(
            meta["regularMarketTime"], timezone.utc
        ).strftime("%Y-%m-%d %H:%M UTC")
    return float(price), meta.get("currency"), stamp


def fetch_splits(
    symbol: str,
    get_json: JsonGetter,
    user_agent: str = YAHOO_UA,
) -> list[SplitEvent]:
    """Return split events as (ISO date, numerator/denominator), oldest first.

    An empty list means the fetch succeeded and Yahoo reported no split
    events. A network or parse failure raises :class:`YahooError` instead,
    so callers never mistake "unknown" for "confirmed no splits" and fall
    back to an inferred split factor.
    """
    url = (
        f"{YAHOO_CHART.format(symbol=symbol)}"
        "?interval=1mo&range=10y&events=splits"
    )
    try:
        payload = get_json(url, user_agent=user_agent)
    except Exception as exc:
        raise YahooError(
            f"could not fetch split history for {symbol}: {exc}"
        ) from exc
    try:
        chart = payload["chart"]
        if not isinstance(chart, dict) or chart.get("error"):
            raise YahooError(f"unexpected chart payload for {symbol}")
        result = chart["result"][0]
        if not isinstance(result, dict):
            raise YahooError(f"unexpected chart payload for {symbol}")
        events = result.get("events") or {}
        if not isinstance(events, dict):
            raise YahooError(f"unexpected split events for {symbol}")
        splits = events.get("splits") or {}
        if not isinstance(splits, dict):
            raise YahooError(f"unexpected split events for {symbol}")
    except YahooError:
        raise
    except (KeyError, IndexError, TypeError) as exc:
        raise YahooError(f"unexpected chart payload for {symbol}") from exc
    out: list[SplitEvent] = []
    for item in splits.values():
        try:
            if not isinstance(item, dict):
                raise ValueError("split event is not an object")
            num = float(item["numerator"])
            den = float(item["denominator"])
            stamp = float(item["date"])
        except (KeyError, TypeError, ValueError) as exc:
            raise YahooError(f"malformed split event for {symbol}") from exc
        if (
            not math.isfinite(num)
            or not math.isfinite(den)
            or not math.isfinite(stamp)
            or num <= 0
            or den <= 0
        ):
            raise YahooError(f"malformed split event for {symbol}")
        try:
            day = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError) as exc:
            raise YahooError(f"malformed split event for {symbol}") from exc
        out.append(SplitEvent(date=day, ratio=num / den))
    return sorted(out, key=lambda s: s.date)
