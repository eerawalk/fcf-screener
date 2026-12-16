"""Offline tests for split adjustment, yields, and thresholds."""

from __future__ import annotations

import pytest

from fcf_screener.compute import (
    AnnualRow,
    SplitEvent,
    adjust_rows,
    apply_split_fallback,
    apply_splits,
    price_thresholds,
    shares_yoy,
    three_year_avg_ps,
    value_screener,
)

# Worked example taken from Booking Holdings' public 10-K figures (USD) and
# the 25:1 split of 2026-04-06. Share counts below are the unadjusted diluted
# weighted averages as filed, before the split.
BKNG_PRICE = 150.50
BKNG_SPLIT = SplitEvent(date="2026-04-06", ratio=25.0)

# FCF after SBC, as reported (USD). Share counts as filed (pre-split).
BKNG_YEARS = [
    AnnualRow(
        end="2023-12-31",
        filed="2024-02-22",
        ocf=7_344_000_000,
        capex=345_000_000,
        sbc=530_000_000,
        diluted_shares=36_528_000,
    ),
    AnnualRow(
        end="2024-12-31",
        filed="2025-02-20",
        ocf=8_323_000_000,
        capex=429_000_000,
        sbc=599_000_000,
        diluted_shares=34_064_000,
    ),
    AnnualRow(
        end="2025-12-31",
        filed="2026-02-18",
        ocf=9_409_000_000,
        capex=322_000_000,
        sbc=613_000_000,
        diluted_shares=32_640_000,
    ),
]


def _yield(rows: list[AnnualRow], price: float) -> float:
    ps3 = three_year_avg_ps(rows)
    assert ps3 is not None
    return ps3 / price


def test_unadjusted_bkng_yield_is_the_bogus_144_percent():
    """Same share base as the 10-K, same post-split price → a nonsense yield."""
    raw_yield = _yield(BKNG_YEARS, BKNG_PRICE)
    assert raw_yield == pytest.approx(1.4416, abs=0.001)
    assert raw_yield * 100 == pytest.approx(144.16, abs=0.1)


def test_bkng_25_for_1_split_corrects_yield_to_about_5_8_percent():
    adjusted = apply_splits(BKNG_YEARS, [BKNG_SPLIT])
    for row in adjusted:
        assert row.split_factor == 25.0
        assert row.shares_adjusted == pytest.approx(row.diluted_shares * 25)
    ps3 = three_year_avg_ps(adjusted)
    assert ps3 == pytest.approx(8.68, abs=0.01)
    adjusted_yield = ps3 / BKNG_PRICE
    assert adjusted_yield == pytest.approx(0.0577, abs=0.001)
    assert adjusted_yield * 100 == pytest.approx(5.8, abs=0.1)
    thresholds = price_thresholds(ps3, (0.07, 0.055, 0.035))
    assert thresholds[0.07] == pytest.approx(123.98, abs=0.05)
    assert thresholds[0.055] == pytest.approx(157.79, abs=0.05)
    assert thresholds[0.035] == pytest.approx(247.95, abs=0.05)


def test_split_after_filing_is_applied_split_before_filing_is_not():
    rows = [
        AnnualRow(
            end="2025-12-31",
            filed="2026-02-18",
            ocf=100,
            capex=10,
            sbc=5,
            diluted_shares=10,
        )
    ]
    later = apply_splits(rows, [SplitEvent(date="2026-04-06", ratio=25)])
    assert later[0].split_factor == 25
    earlier = apply_splits(rows, [SplitEvent(date="2026-02-01", ratio=25)])
    assert earlier[0].split_factor == 1.0


def test_compounded_splits_multiply():
    rows = [
        AnnualRow(
            end="2024-12-31",
            filed="2025-02-01",
            ocf=100,
            capex=10,
            sbc=5,
            diluted_shares=10,
        )
    ]
    adjusted = apply_splits(
        rows,
        [
            SplitEvent(date="2025-06-01", ratio=2),
            SplitEvent(date="2026-06-01", ratio=3),
        ],
    )
    assert adjusted[0].split_factor == 6.0


def test_fallback_uses_outstanding_over_last_10k_when_yahoo_is_empty():
    # Clean 25x: outstanding already post-split, last 10-K still pre-split.
    rows = [
        AnnualRow(end="2024-12-31", diluted_shares=34_064_000, ocf=1, capex=0, sbc=0),
        AnnualRow(end="2025-12-31", diluted_shares=32_640_000, ocf=1, capex=0, sbc=0),
    ]
    adjusted = apply_split_fallback(rows, outstanding=32_640_000 * 25)
    assert adjusted[-1].split_factor == 25
    assert adjusted[0].split_factor == 25


def test_fallback_walks_year_to_year_jumps():
    rows = [
        AnnualRow(end="2023-12-31", diluted_shares=100, ocf=1, capex=0, sbc=0),
        AnnualRow(end="2024-12-31", diluted_shares=200, ocf=1, capex=0, sbc=0),
        AnnualRow(end="2025-12-31", diluted_shares=200, ocf=1, capex=0, sbc=0),
    ]
    adjusted = apply_split_fallback(rows, outstanding=None)
    assert adjusted[-1].split_factor == 1
    assert adjusted[-2].split_factor == 1
    assert adjusted[0].split_factor == 2


def test_shares_yoy_after_split_is_the_buyback_rate_not_the_split():
    adjusted = apply_splits(BKNG_YEARS, [BKNG_SPLIT])
    change = shares_yoy(adjusted)
    # 816.0m / 851.6m - 1 = -4.18%
    assert change == pytest.approx(-0.0418, abs=0.0005)


def test_three_year_average_requires_three_years():
    two = BKNG_YEARS[-2:]
    assert three_year_avg_ps(two) is None
    assert three_year_avg_ps([]) is None


def test_value_screener_wires_financials_price_and_splits():
    financials = {
        "series": {
            "revenue": {
                "annual": [
                    {"end": "2023-12-31", "val": 21_365_000_000},
                    {"end": "2024-12-31", "val": 23_739_000_000},
                    {"end": "2025-12-31", "val": 26_917_000_000},
                ]
            },
            "net_income": None,
            "ocf": {
                "annual": [
                    {"end": "2023-12-31", "val": 7_344_000_000},
                    {"end": "2024-12-31", "val": 8_323_000_000},
                    {"end": "2025-12-31", "val": 9_409_000_000},
                ]
            },
            "capex": {
                "annual": [
                    {"end": "2023-12-31", "val": 345_000_000},
                    {"end": "2024-12-31", "val": 429_000_000},
                    {"end": "2025-12-31", "val": 322_000_000},
                ]
            },
            "sbc": {
                "annual": [
                    {"end": "2023-12-31", "val": 530_000_000},
                    {"end": "2024-12-31", "val": 599_000_000},
                    {"end": "2025-12-31", "val": 613_000_000},
                ]
            },
        },
        "ttm": {
            "ocf": {"val": 9_561_000_000, "end": "2026-09-30", "description": "TTM to 2026-09-30"},
            "capex": {"val": 324_000_000, "end": "2026-09-30", "description": "TTM"},
            "sbc": {"val": 590_000_000, "end": "2026-09-30", "description": "TTM"},
        },
        "diluted": {
            "2023-12-31": 36_528_000,
            "2024-12-31": 34_064_000,
            "2025-12-31": 32_640_000,
        },
        "diluted_filed": {
            "2023-12-31": "2024-02-22",
            "2024-12-31": "2025-02-20",
            "2025-12-31": "2026-02-18",
        },
        "outstanding": 743_700_000,
        "outstanding_note": "cover page 2026-10-26",
    }
    valuation = value_screener(
        financials,
        price=BKNG_PRICE,
        currency="USD",
        price_time="2026-12-04 21:00 UTC",
        splits=[BKNG_SPLIT],
    )
    assert valuation.ttm.fcf == pytest.approx(9_237_000_000)
    assert valuation.ttm.sbc == pytest.approx(590_000_000)
    assert valuation.ttm.fcf_after_sbc == pytest.approx(8_647_000_000)
    assert valuation.fcf_after_sbc_ps_3y == pytest.approx(8.68, abs=0.01)
    assert valuation.yield_3y == pytest.approx(0.0577, abs=0.001)
    assert "25x" in valuation.split_note
    assert "2026-04-06" in valuation.split_note
    assert valuation.shares_yoy == pytest.approx(-0.0418, abs=0.0005)


def test_value_screener_skips_yield_when_currency_is_not_usd():
    financials = {
        "series": {
            "revenue": None,
            "net_income": None,
            "ocf": {"annual": [{"end": y.end, "val": y.ocf} for y in BKNG_YEARS]},
            "capex": {"annual": [{"end": y.end, "val": y.capex} for y in BKNG_YEARS]},
            "sbc": {"annual": [{"end": y.end, "val": y.sbc} for y in BKNG_YEARS]},
        },
        "ttm": {},
        "diluted": {y.end: y.diluted_shares for y in BKNG_YEARS},
        "diluted_filed": {y.end: y.filed for y in BKNG_YEARS},
        "outstanding": None,
    }
    valuation = value_screener(
        financials, price=150.0, currency="EUR", price_time=None, splits=[]
    )
    assert valuation.fcf_after_sbc_ps_3y is not None
    assert valuation.yield_3y is None
    assert valuation.thresholds == {}


def test_unknown_splits_never_infer_a_factor_from_the_share_jump():
    # Outstanding is 25x the last 10-K count, which the fallback would read
    # as a 25:1 split. With the split fetch failed, that guess is forbidden.
    adjusted = adjust_rows(
        BKNG_YEARS,
        splits=[],
        outstanding=32_640_000 * 25,
        splits_known=False,
    )
    assert [row.split_factor for row in adjusted] == [1.0, 1.0, 1.0]


def test_value_screener_withholds_yield_when_split_fetch_failed():
    financials = {
        "series": {
            "revenue": None,
            "net_income": None,
            "ocf": {"annual": [{"end": y.end, "val": y.ocf} for y in BKNG_YEARS]},
            "capex": {"annual": [{"end": y.end, "val": y.capex} for y in BKNG_YEARS]},
            "sbc": {"annual": [{"end": y.end, "val": y.sbc} for y in BKNG_YEARS]},
        },
        "ttm": {},
        "diluted": {y.end: y.diluted_shares for y in BKNG_YEARS},
        "diluted_filed": {y.end: y.filed for y in BKNG_YEARS},
        "outstanding": 32_640_000 * 25,
    }
    valuation = value_screener(
        financials,
        price=BKNG_PRICE,
        currency="USD",
        price_time=None,
        splits=[],
        splits_known=False,
    )
    assert valuation.splits_known is False
    assert valuation.split_note == "unknown (split fetch failed)"
    assert "inferred" not in valuation.split_note
    assert valuation.fcf_after_sbc_ps_3y is None
    assert valuation.yield_3y is None
    assert valuation.thresholds == {}
    assert valuation.shares_yoy is None
