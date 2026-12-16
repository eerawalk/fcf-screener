"""Yahoo chart v8 parsing, with no network."""

from __future__ import annotations

import pytest

from fcf_screener.yahoo import YahooError, fetch_price, fetch_splits

# 1775482200 is the Yahoo event timestamp for the BKNG 25:1 split (2026-04-06).
SPLIT_EPOCH = 1775482200


def test_fetch_splits_reads_numerator_denominator_and_utc_date():
    payload = {
        "chart": {
            "result": [
                {
                    "events": {
                        "splits": {
                            str(SPLIT_EPOCH): {
                                "date": SPLIT_EPOCH,
                                "numerator": 25.0,
                                "denominator": 1.0,
                            }
                        }
                    }
                }
            ]
        }
    }

    def getter(url: str, user_agent: str = ""):
        assert "events=splits" in url
        return payload

    events = fetch_splits("BKNG", getter)
    assert len(events) == 1
    assert events[0].date == "2026-04-06"
    assert events[0].ratio == 25.0


def test_fetch_price_reads_meta():
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "regularMarketPrice": 150.50,
                        "currency": "USD",
                        "regularMarketTime": 1764882000,
                    }
                }
            ]
        }
    }
    price, currency, stamp = fetch_price("BKNG", lambda url, user_agent="": payload)
    assert price == 150.50
    assert currency == "USD"
    assert stamp is not None and "UTC" in stamp


def test_fetch_splits_confirmed_no_splits_returns_empty():
    # A successful fetch with no split events is "confirmed none", which is
    # the only case allowed to return an empty list.
    for result in ({}, {"events": {}}, {"events": {"splits": {}}}):
        payload = {"chart": {"result": [result], "error": None}}
        assert fetch_splits("BKNG", lambda url, user_agent="": payload) == []


def test_fetch_splits_raises_on_a_broken_payload():
    with pytest.raises(YahooError):
        fetch_splits("BKNG", lambda url, user_agent="": {})


def test_fetch_splits_raises_on_network_failure():
    def getter(url: str, user_agent: str = ""):
        raise OSError("connection reset")

    with pytest.raises(YahooError, match="could not fetch split history"):
        fetch_splits("BKNG", getter)


def test_fetch_splits_raises_on_chart_error():
    payload = {
        "chart": {
            "result": None,
            "error": {"code": "Not Found", "description": "No data found"},
        }
    }
    with pytest.raises(YahooError):
        fetch_splits("BKNG", lambda url, user_agent="": payload)


def test_fetch_splits_raises_on_a_malformed_event():
    payload = {
        "chart": {
            "result": [
                {"events": {"splits": {"1": {"date": SPLIT_EPOCH, "numerator": 25.0}}}}
            ]
        }
    }
    with pytest.raises(YahooError, match="malformed split event"):
        fetch_splits("BKNG", lambda url, user_agent="": payload)
