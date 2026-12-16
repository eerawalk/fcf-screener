"""CLI tests with the network replaced by fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fcf_screener.cli import main, parse_yields, report_path
from fcf_screener.sec import SecConfigError, require_user_agent

FIXTURE = Path(__file__).parent / "fixtures" / "bkng_like_facts.json"
FACTS = json.loads(FIXTURE.read_text(encoding="utf-8"))

TICKERS_PAYLOAD = {
    "0": {"cik_str": 1075531, "ticker": "BKNG", "title": "Booking Holdings Inc."},
    "1": {"cik_str": 789019, "ticker": "MSFT", "title": "Microsoft Corp"},
}

YAHOO_PRICE = {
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

YAHOO_SPLITS = {
    "chart": {
        "result": [
            {
                "events": {
                    "splits": {
                        "1775482200": {
                            "date": 1775482200,
                            "numerator": 25.0,
                            "denominator": 1.0,
                        }
                    }
                }
            }
        ]
    }
}


def _fake_get_json(url: str, user_agent: str = "", opener=None, retries: int = 3, timeout: int = 40):
    if "company_tickers.json" in url:
        return TICKERS_PAYLOAD
    if "companyfacts" in url:
        return FACTS
    if "submissions" in url:
        return {"sic": "4700", "sicDescription": "Transportation Services", "tickers": ["BKNG"]}
    if "events=splits" in url:
        return YAHOO_SPLITS
    if "finance/chart" in url:
        return YAHOO_PRICE
    raise AssertionError(f"unexpected URL in offline test: {url}")


def test_parse_yields_accepts_percent_points_only():
    assert parse_yields("7,5.5,3.5") == [0.07, 0.055, 0.035]
    with pytest.raises(Exception):
        parse_yields("0.07")
    with pytest.raises(Exception):
        parse_yields("-1")
    with pytest.raises(Exception):
        parse_yields("")


def test_require_user_agent_rejects_a_blank_value():
    with pytest.raises(SecConfigError):
        require_user_agent("")
    assert require_user_agent("Your Name you@example.com") == "Your Name you@example.com"


def test_cli_prints_table_and_writes_out_files(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SEC_USER_AGENT", "Your Name you@example.com")
    monkeypatch.setattr("fcf_screener.cli.get_json", _fake_get_json)
    monkeypatch.setattr("fcf_screener.sec.time.sleep", lambda _s: None)

    out_dir = tmp_path / "reports"
    code = main(["BKNG", "--no-cache", "--out", str(out_dir)])
    captured = capsys.readouterr()
    assert code == 0
    assert "BKNG" in captured.out
    assert "5.77%" in captured.out
    assert "25x" in captured.out
    report = out_dir / "BKNG.md"
    assert report.is_file()
    text = report.read_text(encoding="utf-8")
    assert "Booking Holdings Inc." in text
    assert "8.68" in text
    assert "wrote" in captured.err


def test_cli_missing_user_agent_exits_2(monkeypatch, capsys):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    code = main(["BKNG", "--no-cache"])
    captured = capsys.readouterr()
    assert code == 2
    assert "SEC_USER_AGENT" in captured.err
    assert "Your Name you@example.com" in captured.err


def test_cli_unknown_ticker_is_a_row_error(monkeypatch, capsys):
    monkeypatch.setenv("SEC_USER_AGENT", "Your Name you@example.com")
    monkeypatch.setattr("fcf_screener.cli.get_json", _fake_get_json)
    monkeypatch.setattr("fcf_screener.sec.time.sleep", lambda _s: None)
    code = main(["ZZZZ", "--no-cache"])
    captured = capsys.readouterr()
    assert code == 1
    assert "ZZZZ" in captured.out
    assert "no SEC CIK" in captured.out or "no SEC CIK" in captured.err


def test_parse_yields_rejects_non_finite_values():
    for text in ("nan", "inf", "-inf", "7,nan", "Infinity"):
        with pytest.raises(Exception):
            parse_yields(text)


def test_report_path_sanitizes_ticker_and_blocks_traversal(tmp_path):
    assert report_path(tmp_path, "BKNG") == tmp_path / "BKNG.md"
    assert report_path(tmp_path, "BRK/B") == tmp_path / "BRK_B.md"
    traversal = report_path(tmp_path, "../../etc/passwd")
    assert traversal.parent == tmp_path
    assert traversal.name.endswith(".md")
    assert "/" not in traversal.name
    with pytest.raises(ValueError):
        report_path(tmp_path, "../..")


def test_cli_out_pointing_to_an_existing_file_is_a_clean_error(tmp_path, capsys):
    existing = tmp_path / "reports"
    existing.write_text("not a directory", encoding="utf-8")
    code = main(["BKNG", "--no-cache", "--out", str(existing)])
    captured = capsys.readouterr()
    assert code == 2
    assert "--out" in captured.err
    assert "existing file" in captured.err
    assert "Traceback" not in captured.err


def test_cli_split_fetch_failure_is_an_error_not_an_inferred_factor(
    monkeypatch, capsys
):
    def failing_splits(url, user_agent="", opener=None, retries=3, timeout=40):
        if "events=splits" in url:
            raise OSError("connection reset")
        return _fake_get_json(url, user_agent=user_agent)

    monkeypatch.setenv("SEC_USER_AGENT", "Your Name you@example.com")
    monkeypatch.setattr("fcf_screener.cli.get_json", failing_splits)
    monkeypatch.setattr("fcf_screener.sec.time.sleep", lambda _s: None)
    code = main(["BKNG", "--no-cache"])
    captured = capsys.readouterr()
    assert code == 1
    assert "could not fetch split history" in captured.err
    assert "inferred" not in captured.out
    assert "25x" not in captured.out


def _run_cli(monkeypatch, argv, getter=_fake_get_json):
    monkeypatch.setenv("SEC_USER_AGENT", "Your Name you@example.com")
    monkeypatch.setattr("fcf_screener.cli.get_json", getter)
    monkeypatch.setattr("fcf_screener.sec.time.sleep", lambda _s: None)
    return main(argv)


def test_cli_format_csv_and_json(monkeypatch, capsys):
    assert _run_cli(monkeypatch, ["BKNG", "--no-cache", "--format", "csv"]) == 0
    out = capsys.readouterr().out
    header, row = out.strip().splitlines()
    assert header.startswith("ticker,price_usd,fcf_ttm_usd")
    assert "price_at_7pct_usd" in header
    assert row.startswith("BKNG,150.5,")

    assert _run_cli(monkeypatch, ["BKNG", "--no-cache", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload[0]["ticker"] == "BKNG"
    assert payload[0]["yield_3y"] == pytest.approx(0.0577, abs=0.001)
    assert payload[0]["thresholds"][0]["yield"] == 0.07
    assert payload[0]["error"] is None


def test_cli_sort_and_watchlist_file(monkeypatch, capsys, tmp_path):
    watchlist = tmp_path / "watchlist.txt"
    watchlist.write_text("# comment\nBKNG\n\nZZZZ  # unknown, sorts last\n", encoding="utf-8")
    code = _run_cli(
        monkeypatch,
        ["--no-cache", "--file", str(watchlist), "--sort", "yield"],
    )
    assert code == 1  # ZZZZ has no CIK
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[2].startswith("| BKNG |")
    assert lines[3].startswith("| ZZZZ |")


def test_cli_missing_watchlist_is_a_clean_error(capsys, tmp_path):
    code = main(["--file", str(tmp_path / "nope.txt")])
    captured = capsys.readouterr()
    assert code == 2
    assert "could not read --file" in captured.err


def test_cli_cache_dir_avoids_second_sec_download(monkeypatch, capsys, tmp_path):
    calls = []

    def counting(url, user_agent="", **kwargs):
        calls.append(url)
        return _fake_get_json(url, user_agent=user_agent)

    argv = ["BKNG", "--cache-dir", str(tmp_path / "cache")]
    assert _run_cli(monkeypatch, argv, getter=counting) == 0
    capsys.readouterr()
    sec_calls_first = [u for u in calls if "sec.gov" in u]
    assert sec_calls_first
    calls.clear()
    assert _run_cli(monkeypatch, argv, getter=counting) == 0
    capsys.readouterr()
    assert [u for u in calls if "sec.gov" in u] == []
    assert any("finance/chart" in u for u in calls)  # Yahoo stays live


def test_cli_financial_sic_and_shared_cik_notes(monkeypatch, capsys):
    def getter(url, user_agent="", **kwargs):
        if "submissions" in url:
            return {
                "sic": "6021",
                "sicDescription": "National Commercial Banks",
                "tickers": ["BKNG", "MSFT"],
            }
        return _fake_get_json(url, user_agent=user_agent)

    # BKNG and MSFT resolve to different CIKs in the fake map, so also
    # exercise the batch check by screening BKNG twice via two symbols:
    # here the submissions tickers alone must already flag multi-class.
    assert _run_cli(monkeypatch, ["BKNG", "--no-cache"], getter=getter) == 0
    out = capsys.readouterr().out
    assert "SIC 6021: Financial" in out
    assert "multi-class CIK, also covers MSFT" in out


def test_cli_shared_cik_in_one_run_is_flagged_on_both_rows(monkeypatch, capsys):
    def getter(url, user_agent="", **kwargs):
        if "company_tickers.json" in url:
            return {"0": {"cik_str": 1652044, "ticker": "GOOG", "title": "Alphabet"}}
        if "submissions" in url:
            return {"sic": "7370", "tickers": ["GOOG"]}
        return _fake_get_json(url, user_agent=user_agent)

    code = _run_cli(monkeypatch, ["GOOG", "GOOGL", "--no-cache"], getter=getter)
    assert code == 0
    out = capsys.readouterr().out
    assert "shared CIK in this run with GOOGL" in out
    assert "shared CIK in this run with GOOG " in out or "shared CIK in this run with GOOG (" in out
