"""Command-line entry point: ``python -m fcf_screener TICKER ...``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fcf_screener import __version__
from fcf_screener.compute import DEFAULT_YIELDS, Valuation, value_screener
from fcf_screener.http import get_json
from fcf_screener.report import summary_table, ticker_markdown
from fcf_screener.sec import (
    SecConfigError,
    fetch_companyfacts,
    load_ticker_ciks,
    parse_financials,
    require_user_agent,
    resolve_cik,
)
from fcf_screener.yahoo import fetch_price, fetch_splits


def parse_yields(text: str) -> list[float]:
    """Parse a comma-separated list of percentage points (``7,5.5,3.5``)."""
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if not parts:
        raise argparse.ArgumentTypeError("need at least one yield, for example 7,5.5,3.5")
    out: list[float] = []
    for part in parts:
        try:
            value = float(part)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"not a number: {part}") from exc
        if value <= 0:
            raise argparse.ArgumentTypeError(f"yield must be positive: {part}")
        # Values such as 7 mean 7%. Values already in decimal form (0.07) are
        # rejected so a typo cannot silently become a 0.07% hurdle.
        if value <= 1:
            raise argparse.ArgumentTypeError(
                f"{part} looks like a decimal, not a percentage. "
                "Pass 7 for 7%, 5.5 for 5.5%."
            )
        out.append(value / 100.0)
    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fcf-screener",
        description=(
            "Screen US-listed stocks by free-cash-flow yield after stock-based "
            "compensation, with share counts adjusted for later stock splits."
        ),
    )
    parser.add_argument("tickers", nargs="+", help="one or more ticker symbols (for example BKNG MSFT)")
    parser.add_argument(
        "--out",
        metavar="DIR",
        type=Path,
        help="write a markdown report for each ticker into this directory",
    )
    parser.add_argument(
        "--yields",
        default="7,5.5,3.5",
        type=parse_yields,
        help="comma-separated target yields in percent (default: 7,5.5,3.5)",
    )
    parser.add_argument("--version", action="version", version=f"fcf-screener {__version__}")
    return parser


def screen_ticker(
    ticker: str,
    ciks: dict[str, int],
    user_agent: str,
) -> tuple[Valuation, dict]:
    """Fetch public data and compute the valuation for one ticker."""
    symbol = ticker.upper()
    cik = resolve_cik(symbol, ciks)
    if cik is None:
        raise RuntimeError(f"no SEC CIK for {symbol} (US filings only)")
    facts = fetch_companyfacts(cik, get_json, user_agent)
    financials = parse_financials(facts)
    if financials is None:
        raise RuntimeError(f"no usable operating-cash-flow data in SEC filings for {symbol}")
    try:
        price, currency, price_time = fetch_price(symbol, get_json)
    except Exception as exc:
        raise RuntimeError(f"could not fetch a Yahoo price for {symbol}: {exc}") from exc
    splits = fetch_splits(symbol, get_json)
    financials["cik"] = cik
    return (
        value_screener(financials, price, currency, price_time, splits),
        financials,
    )


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    args = build_parser().parse_args(argv)
    tickers = [t.strip().upper() for t in args.tickers if t.strip()]
    if not tickers:
        print("error: provide at least one ticker", file=sys.stderr)
        return 2

    try:
        user_agent = require_user_agent()
    except SecConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        ciks = load_ticker_ciks(get_json, user_agent)
    except Exception as exc:
        hint = ""
        err = str(exc)
        if "403" in err:
            hint = (
                " The SEC often rejects User-Agents that look like a bot. "
                "Try a contact string such as 'Your Name you@example.com'."
            )
        print(f"error: could not download the SEC ticker list: {exc}.{hint}", file=sys.stderr)
        return 1

    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)

    yields: list[float] = list(args.yields) if args.yields else list(DEFAULT_YIELDS)
    collected: list[tuple[str, Valuation | None, str | None]] = []
    details: dict[str, tuple[Valuation, dict]] = {}

    for ticker in tickers:
        try:
            valuation, financials = screen_ticker(ticker, ciks, user_agent)
            # Recompute with the user-supplied yield hurdles.
            valuation = value_screener(
                financials,
                valuation.price,
                valuation.currency,
                valuation.price_time,
                valuation.splits,
                yields=yields,
            )
            collected.append((ticker, valuation, None))
            details[ticker] = (valuation, financials)
        except Exception as exc:
            collected.append((ticker, None, str(exc)))
            print(f"{ticker}: {exc}", file=sys.stderr)

    table = summary_table(collected, yields)
    sys.stdout.write(table)

    if args.out is not None:
        for ticker, pair in details.items():
            valuation, financials = pair
            text = ticker_markdown(
                ticker,
                valuation,
                entity=financials.get("entity"),
                cik=financials.get("cik"),
                concepts_used=financials.get("concepts_used"),
                yields=yields,
            )
            path = args.out / f"{ticker}.md"
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path}", file=sys.stderr)

    return 0 if all(err is None for _, _, err in collected) else 1


if __name__ == "__main__":
    raise SystemExit(main())
