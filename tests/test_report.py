"""Markdown rendering tests."""

from __future__ import annotations

from datetime import datetime, timezone

from fcf_screener.compute import SplitEvent, value_screener
from fcf_screener.report import summary_table, ticker_markdown
from fcf_screener.sec import parse_financials
import json
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "bkng_like_facts.json"
YIELDS = [0.07, 0.055, 0.035]


def _valuation():
    parsed = parse_financials(json.loads(FIXTURE.read_text(encoding="utf-8")))
    return value_screener(
        parsed,
        price=150.50,
        currency="USD",
        price_time="2026-12-04 21:00 UTC",
        splits=[SplitEvent(date="2026-04-06", ratio=25.0)],
        yields=YIELDS,
    )


def test_summary_table_has_required_columns_and_bkng_figures():
    valuation = _valuation()
    table = summary_table([("BKNG", valuation, None)], YIELDS)
    for header in (
        "Ticker",
        "Price (USD)",
        "FCF TTM (USD m)",
        "SBC TTM (USD m)",
        "FCF after SBC / sh, 3y avg (USD)",
        "Yield",
        "Price @ 7%",
        "Price @ 5.5%",
        "Price @ 3.5%",
        "Split adj.",
        "Shares YoY",
    ):
        assert header in table
    assert "BKNG" in table
    assert "150.50" in table
    assert "9,237.0" in table
    assert "590.0" in table
    assert "8.68" in table
    assert "5.77%" in table
    assert "123.98" in table
    assert "157.79" in table
    assert "247.95" in table
    assert "25x" in table
    assert "-4.2%" in table


def test_summary_table_puts_errors_in_the_row():
    table = summary_table([("ZZZZ", None, "no SEC CIK for ZZZZ (US filings only)")], YIELDS)
    assert "ZZZZ" in table
    assert "no SEC CIK" in table


def test_ticker_markdown_lists_annual_rows_and_disclaimer():
    valuation = _valuation()
    text = ticker_markdown(
        "BKNG",
        valuation,
        entity="Booking Holdings Inc.",
        cik=1075531,
        concepts_used={"ocf": "NetCashProvidedByUsedInOperatingActivities"},
        yields=YIELDS,
        generated_at=datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc),
    )
    assert text.startswith("# BKNG — Booking Holdings Inc.")
    assert "0001075531" in text
    assert "not investment advice" in text.lower()
    assert "2023-12-31" in text
    assert "x25 split" in text
    assert "Yahoo Finance chart v8" in text
    assert "SEC EDGAR" in text


def test_sort_rows_orders_and_puts_errors_last():
    from fcf_screener.compute import TtmWindow, Valuation
    from fcf_screener.report import sort_rows, summary_csv, summary_json
    import json as _json

    def val(yield_3y, fcf):
        return Valuation(
            price=100.0, currency="USD", price_time=None,
            ttm=TtmWindow(end="2025-12-31", fcf=fcf, sbc=1.0,
                          fcf_after_sbc=fcf - 1, description=None),
            fcf_after_sbc_ps_3y=5.0, yield_3y=yield_3y,
            thresholds={0.07: 71.4}, shares_yoy=-0.01, splits=[],
            split_note="none", outstanding=None, outstanding_note=None,
            years=[], notes=["SIC 6021: Financial"],
        )

    rows = [("AAA", val(0.03, 10.0), None), ("BBB", val(0.09, 5.0), None),
            ("ZZZ", None, "no SEC CIK")]
    assert [r[0] for r in sort_rows(rows, "yield")] == ["BBB", "AAA", "ZZZ"]
    assert [r[0] for r in sort_rows(rows, "fcf_ttm")] == ["AAA", "BBB", "ZZZ"]
    assert [r[0] for r in sort_rows(rows, "ticker")] == ["AAA", "BBB", "ZZZ"]
    assert [r[0] for r in sort_rows(rows, None)] == ["AAA", "BBB", "ZZZ"]

    csv_text = summary_csv(rows, [0.07])
    assert "SIC 6021: Financial" in csv_text
    assert csv_text.strip().splitlines()[-1].endswith("no SEC CIK")
    payload = _json.loads(summary_json(rows, [0.07]))
    assert payload[0]["notes"] == ["SIC 6021: Financial"]
    assert payload[2] == {"ticker": "ZZZ", "error": "no SEC CIK"}
