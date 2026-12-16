"""Command-line entry point: ``python -m fcf_screener TICKER ...``."""

from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

from fcf_screener import __version__
from fcf_screener.cache import DEFAULT_CACHE_DIR, DEFAULT_TTL_HOURS, DiskCache, cached_getter
from fcf_screener.compute import DEFAULT_YIELDS, Valuation, value_screener
from fcf_screener.http import get_json
from fcf_screener.report import (
    SORT_KEYS,
    sort_rows,
    summary_csv,
    summary_json,
    summary_table,
    ticker_markdown,
)
from fcf_screener.sec import (
    SecConfigError,
    fetch_companyfacts,
    fetch_submissions,
    issuer_notes,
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
        if not math.isfinite(value):
            raise argparse.ArgumentTypeError(f"yield must be a finite number: {part}")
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


def report_path(out_dir: Path, ticker: str) -> Path:
    """Path of the per-ticker report inside ``out_dir``.

    Ticker text is user input, so anything that is not a plain filename
    character (path separators included) is replaced, and leading dots are
    stripped. A ticker such as ``../../etc/passwd`` therefore still lands
    as one ``.md`` file directly inside ``out_dir``.
    """
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", ticker.strip()).strip("._")
    if not name:
        raise ValueError(f"cannot build a report filename from ticker {ticker!r}")
    path = out_dir / f"{name}.md"
    if path.parent != out_dir:
        raise ValueError(f"cannot build a report filename from ticker {ticker!r}")
    return path


def parse_watchlist(text: str) -> list[str]:
    """Tickers from a watchlist file: one per line, ``#`` comments ignored.

    Whitespace- and comma-separated tickers on one line also work, so a
    pasted row from a spreadsheet does not need reformatting.
    """
    out: list[str] = []
    for line in text.splitlines():
        line = line.split("#", 1)[0]
        for token in re.split(r"[\s,;]+", line):
            token = token.strip().upper()
            if token and token not in out:
                out.append(token)
    return out


def parse_cache_ttl(text: str) -> float:
    """Cache TTL in hours: a finite, non-negative number."""
    try:
        value = float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a number: {text}") from exc
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError(
            f"cache TTL must be a finite number of hours >= 0: {text}"
        )
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fcf-screener",
        description=(
            "Screen US-listed stocks by free-cash-flow yield after stock-based "
            "compensation, with share counts adjusted for later stock splits."
        ),
    )
    parser.add_argument(
        "tickers",
        nargs="*",
        help="ticker symbols (for example BKNG MSFT); optional with --file",
    )
    parser.add_argument(
        "--file",
        metavar="PATH",
        type=Path,
        help="watchlist file: one ticker per line, blank lines and # comments ignored",
    )
    parser.add_argument(
        "--format",
        choices=("table", "csv", "json"),
        default="table",
        help="stdout format (default: table); csv/json are for piping into other tools",
    )
    parser.add_argument(
        "--sort",
        choices=SORT_KEYS,
        default=None,
        help="sort rows (descending for yield/fcf_ttm/sbc_ttm, ascending for ticker/shares_yoy)",
    )
    parser.add_argument(
        "--cache-dir",
        metavar="DIR",
        type=Path,
        default=DEFAULT_CACHE_DIR,
        help="directory for cached SEC responses (default: ~/.cache/fcf-screener)",
    )
    parser.add_argument(
        "--cache-ttl",
        metavar="HOURS",
        type=parse_cache_ttl,
        default=DEFAULT_TTL_HOURS,
        help="hours a cached SEC response stays fresh (default: 24)",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="do not read or write the SEC response cache",
    )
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
    getter=None,
) -> tuple[Valuation, dict]:
    """Fetch public data and compute the valuation for one ticker."""
    fetch = getter if getter is not None else get_json
    symbol = ticker.upper()
    cik = resolve_cik(symbol, ciks)
    if cik is None:
        raise RuntimeError(f"no SEC CIK for {symbol} (US filings only)")
    facts = fetch_companyfacts(cik, fetch, user_agent)
    financials = parse_financials(facts)
    if financials is None:
        raise RuntimeError(f"no usable operating-cash-flow data in SEC filings for {symbol}")
    try:
        price, currency, price_time = fetch_price(symbol, fetch)
    except Exception as exc:
        raise RuntimeError(f"could not fetch a Yahoo price for {symbol}: {exc}") from exc
    try:
        splits = fetch_splits(symbol, fetch)
    except Exception as exc:
        # Unknown split history is not "no splits": fail this ticker
        # cleanly instead of printing an inferred split factor.
        raise RuntimeError(
            f"could not fetch split history for {symbol}: {exc}"
        ) from exc
    try:
        notes = issuer_notes(fetch_submissions(cik, fetch, user_agent), symbol)
    except Exception:
        # SIC / multi-class metadata is a warning layer, not the valuation
        # itself: flag it as unverified instead of dropping the ticker.
        notes = ["SIC/multi-class check failed (unverified)"]
    financials["cik"] = cik
    financials["notes"] = notes
    return (
        value_screener(financials, price, currency, price_time, splits, notes=notes),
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
    if args.file is not None:
        try:
            watchlist = parse_watchlist(args.file.read_text(encoding="utf-8"))
        except OSError as exc:
            print(f"error: could not read --file {args.file}: {exc}", file=sys.stderr)
            return 2
        for ticker in watchlist:
            if ticker not in tickers:
                tickers.append(ticker)
    if not tickers:
        print(
            "error: provide at least one ticker, or a --file watchlist",
            file=sys.stderr,
        )
        return 2

    if args.out is not None and args.out.exists() and not args.out.is_dir():
        print(
            f"error: --out {args.out} is an existing file, not a directory",
            file=sys.stderr,
        )
        return 2

    try:
        user_agent = require_user_agent()
    except SecConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    cache = None
    if not args.no_cache:
        cache = DiskCache(args.cache_dir, ttl_seconds=args.cache_ttl * 3600)
    fetch = cached_getter(get_json, cache)

    try:
        ciks = load_ticker_ciks(fetch, user_agent)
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
        try:
            args.out.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            print(
                f"error: could not create --out directory {args.out}: {exc}",
                file=sys.stderr,
            )
            return 2

    yields: list[float] = list(args.yields) if args.yields else list(DEFAULT_YIELDS)
    collected: list[tuple[str, Valuation | None, str | None]] = []
    details: dict[str, tuple[Valuation, dict]] = {}

    for ticker in tickers:
        try:
            valuation, financials = screen_ticker(ticker, ciks, user_agent, getter=fetch)
            # Recompute with the user-supplied yield hurdles.
            valuation = value_screener(
                financials,
                valuation.price,
                valuation.currency,
                valuation.price_time,
                valuation.splits,
                yields=yields,
                splits_known=valuation.splits_known,
                notes=valuation.notes,
            )
            collected.append((ticker, valuation, None))
            details[ticker] = (valuation, financials)
        except Exception as exc:
            collected.append((ticker, None, str(exc)))
            print(f"{ticker}: {exc}", file=sys.stderr)

    # Batch-level multi-class check: two requested tickers, one CIK.
    by_cik: dict[int, list[str]] = {}
    for ticker, (_valuation, financials) in details.items():
        by_cik.setdefault(financials["cik"], []).append(ticker)
    for shared in by_cik.values():
        if len(shared) > 1:
            for ticker in shared:
                others = ", ".join(t for t in shared if t != ticker)
                note = f"shared CIK in this run with {others} (multi-class)"
                valuation = details[ticker][0]
                if note not in valuation.notes:
                    valuation.notes.append(note)

    collected = sort_rows(collected, args.sort)
    if args.format == "csv":
        sys.stdout.write(summary_csv(collected, yields))
    elif args.format == "json":
        sys.stdout.write(summary_json(collected, yields))
    else:
        sys.stdout.write(summary_table(collected, yields))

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
            try:
                path = report_path(args.out, ticker)
            except ValueError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path}", file=sys.stderr)

    return 0 if all(err is None for _, _, err in collected) else 1


if __name__ == "__main__":
    raise SystemExit(main())
