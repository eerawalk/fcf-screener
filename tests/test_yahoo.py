"""Yahoo chart v8 parsing, with no network."""

from __future__ import annotations

from fcf_screener.yahoo import fetch_price, fetch_splits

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


def test_fetch_splits_returns_empty_on_a_broken_payload():
    assert fetch_splits("BKNG", lambda url, user_agent="": {}) == []
