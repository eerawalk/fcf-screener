"""Price and split events from Yahoo Finance chart v8."""

from __future__ import annotations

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
    """Return split events as (ISO date, numerator/denominator), oldest first."""
    url = (
        f"{YAHOO_CHART.format(symbol=symbol)}"
        "?interval=1mo&range=10y&events=splits"
    )
    try:
        payload = get_json(url, user_agent=user_agent)
        result = payload["chart"]["result"][0]
    except Exception:
        return []
    events = (result.get("events") or {}).get("splits") or {}
    out: list[SplitEvent] = []
    for item in events.values():
        num = float(item.get("numerator") or 0)
        den = float(item.get("denominator") or 0)
        if num <= 0 or den <= 0 or "date" not in item:
            continue
        day = datetime.fromtimestamp(item["date"], timezone.utc).date().isoformat()
        out.append(SplitEvent(date=day, ratio=num / den))
    return sorted(out, key=lambda s: s.date)
