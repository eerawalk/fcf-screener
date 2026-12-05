"""Offline tests for SEC XBRL parsing and the TTM window."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fcf_screener.compute import value_screener, SplitEvent
from fcf_screener.sec import (
    annual_facts,
    duration_days,
    facts_for,
    parse_financials,
    resolve_cik,
    ttm,
)

FIXTURE = Path(__file__).parent / "fixtures" / "bkng_like_facts.json"


def load_facts() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_annual_facts_keep_only_full_year_periods():
    facts = load_facts()
    ocf = facts_for(facts, "NetCashProvidedByUsedInOperatingActivities", "USD")
    yearly = annual_facts(ocf)
    ends = [f["end"] for f in yearly]
    assert ends == ["2023-12-31", "2024-12-31", "2025-12-31"]
    assert all(350 <= duration_days(f) <= 380 for f in yearly)


def test_ttm_is_last_year_plus_current_ytd_minus_prior_ytd():
    parsed = parse_financials(load_facts())
    assert parsed is not None
    ocf = ttm(parsed["series"]["ocf"])
    # 9,409 + 8,071 - 7,919 = 9,561
    assert ocf["val"] == 9_561_000_000
    assert ocf["end"] == "2026-09-30"
    capex = ttm(parsed["series"]["capex"])
    # 322 + 242 - 240 = 324
    assert capex["val"] == 324_000_000
    sbc = ttm(parsed["series"]["sbc"])
    # 613 + 400 - 423 = 590
    assert sbc["val"] == 590_000_000


def test_parse_financials_and_split_adjusted_yield_on_fixture():
    parsed = parse_financials(load_facts())
    assert parsed is not None
    assert parsed["entity"] == "Booking Holdings Inc."
    assert parsed["outstanding"] == 743_700_000
    assert parsed["diluted"]["2025-12-31"] == 32_640_000
    valuation = value_screener(
        parsed,
        price=150.50,
        currency="USD",
        price_time="2026-12-04 21:00 UTC",
        splits=[SplitEvent(date="2026-04-06", ratio=25.0)],
    )
    assert valuation.ttm.fcf == pytest.approx(9_237_000_000)
    assert valuation.ttm.sbc == pytest.approx(590_000_000)
    assert valuation.yield_3y == pytest.approx(0.0577, abs=0.001)
    assert valuation.fcf_after_sbc_ps_3y == pytest.approx(8.68, abs=0.01)


def test_concept_gap_is_filled_from_an_older_tag():
    # Newest year only exists on Revenues; an earlier year only exists on the
    # contract-revenue tag. The series should contain both years.
    facts = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {
                                "start": "2025-01-01",
                                "end": "2025-12-31",
                                "val": 100,
                                "form": "10-K",
                                "filed": "2026-02-01",
                                "accn": "a",
                            }
                        ]
                    }
                },
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {
                        "USD": [
                            {
                                "start": "2024-01-01",
                                "end": "2024-12-31",
                                "val": 80,
                                "form": "10-K",
                                "filed": "2025-02-01",
                                "accn": "b",
                            }
                        ]
                    }
                },
            }
        }
    }
    from fcf_screener.sec import CONCEPTS, series

    block = series(facts, CONCEPTS["revenue"])
    assert block is not None
    by_end = {f["end"]: f["val"] for f in block["annual"]}
    assert by_end["2025-12-31"] == 100
    assert by_end["2024-12-31"] == 80


def test_resolve_cik_uses_class_aliases():
    ciks = {"GOOG": 1652044}
    assert resolve_cik("GOOGL", ciks) == 1652044
    assert resolve_cik("MSFT", {"MSFT": 789019}) == 789019
    assert resolve_cik("NOPE", ciks) is None


def test_stale_cover_page_falls_back_to_diluted_quarter():
    facts = {
        "facts": {
            "us-gaap": {
                "WeightedAverageNumberOfDilutedSharesOutstanding": {
                    "units": {
                        "shares": [
                            {
                                "start": "2026-07-01",
                                "end": "2026-09-30",
                                "val": 50_000_000,
                                "form": "10-Q",
                                "filed": "2026-11-01",
                                "accn": "new",
                            }
                        ]
                    }
                }
            },
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "units": {
                        "shares": [
                            {
                                "end": "2025-01-15",
                                "val": 40_000_000,
                                "form": "10-K",
                                "filed": "2025-02-01",
                                "accn": "old",
                            }
                        ]
                    }
                }
            },
        }
    }
    from fcf_screener.sec import shares_outstanding

    value, note = shares_outstanding(facts)
    assert value == 50_000_000
    assert note is not None and "stale" in note
