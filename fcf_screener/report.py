"""Markdown tables for the CLI and for --out per-ticker files."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone

from fcf_screener.compute import AnnualRow, Valuation

MILLION = 1_000_000.0


def fmt_num(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{value:,.{decimals}f}"


def fmt_millions(value: float | None, decimals: int = 1) -> str:
    if value is None:
        return "n/a"
    return f"{value / MILLION:,.{decimals}f}"


def fmt_pct(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.{decimals}f}%"


def fmt_price(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:,.2f}"


def _threshold_columns(yields: list[float]) -> list[str]:
    def label(y: float) -> str:
        pct = y * 100
        if abs(pct - round(pct)) < 1e-9:
            return f"Price @ {int(round(pct))}%"
        text = f"{pct:.1f}".rstrip("0").rstrip(".")
        return f"Price @ {text}%"

    return [label(y) for y in yields]


def summary_table(
    rows: list[tuple[str, Valuation | None, str | None]],
    yields: list[float],
) -> str:
    """One markdown table for every ticker that was requested."""
    extra = _threshold_columns(yields)
    header = [
        "Ticker",
        "Price (USD)",
        "FCF TTM (USD m)",
        "SBC TTM (USD m)",
        "FCF after SBC / sh, 3y avg (USD)",
        "Yield",
        *extra,
        "Split adj.",
        "Shares YoY",
        "Notes",
    ]
    align = ["---"] + ["---:"] * (len(header) - 2) + ["---"]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(align) + " |",
    ]
    for ticker, valuation, error in rows:
        if error or valuation is None:
            cells = [ticker] + ["n/a"] * (len(header) - 2) + [error or "n/a"]
            # Keep the error in the last text column (Split adj. is more
            # discoverable if we put it under Split adj. and leave Shares YoY blank).
            cells = [ticker, "n/a", "n/a", "n/a", "n/a", "n/a"]
            cells += ["n/a"] * len(yields)
            cells += [(error or "error").replace("|", "/"), "n/a", ""]
            lines.append("| " + " | ".join(cells) + " |")
            continue
        cells = [
            ticker,
            fmt_price(valuation.price),
            fmt_millions(valuation.ttm.fcf),
            fmt_millions(valuation.ttm.sbc),
            fmt_num(valuation.fcf_after_sbc_ps_3y, 2),
            fmt_pct(valuation.yield_3y, 2),
        ]
        for y in yields:
            cells.append(fmt_price(valuation.thresholds.get(y)))
        cells.append(valuation.split_note)
        cells.append(fmt_pct(valuation.shares_yoy, 1))
        cells.append("; ".join(valuation.notes).replace("|", "/"))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def _annual_table(years: list[AnnualRow]) -> str:
    header = (
        "| Year ended | Revenue (USD m) | OCF (USD m) | Capex (USD m) | "
        "FCF (USD m) | SBC (USD m) | FCF after SBC (USD m) | "
        "Diluted shares (m) | FCF after SBC / sh (USD) |"
    )
    align = "|---|---:|---:|---:|---:|---:|---:|---:|---:|"
    lines = [header, align]
    for row in years:
        shares = row.shares_adjusted
        share_txt = "n/a"
        if shares is not None:
            share_txt = fmt_millions(shares, 1)
            if abs(row.split_factor - 1.0) > 1e-6:
                factor = (
                    str(int(row.split_factor))
                    if abs(row.split_factor - round(row.split_factor)) < 1e-6
                    else f"{row.split_factor:g}"
                )
                share_txt += f" (x{factor} split)"
        lines.append(
            "| "
            + " | ".join(
                [
                    row.end,
                    fmt_millions(row.revenue),
                    fmt_millions(row.ocf),
                    fmt_millions(row.capex),
                    fmt_millions(row.fcf),
                    fmt_millions(row.sbc),
                    fmt_millions(row.fcf_after_sbc),
                    share_txt,
                    fmt_num(row.fcf_after_sbc_ps, 2),
                ]
            )
            + " |"
        )
    return "\n".join(lines)


def ticker_markdown(
    ticker: str,
    valuation: Valuation,
    *,
    entity: str | None,
    cik: int | None,
    concepts_used: dict[str, str | None] | None,
    yields: list[float],
    generated_at: datetime | None = None,
) -> str:
    """A standalone markdown report for one ticker."""
    when = (generated_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    name = entity or ticker
    cik_txt = f"{cik:010d}" if cik is not None else "n/a"
    price_src = valuation.price_time or "n/a"
    lines = [
        f"# {ticker} — {name}",
        "",
        f"Generated: {when} | Price: {fmt_price(valuation.price)} "
        f"{valuation.currency or 'USD'} (Yahoo chart v8, {price_src}) | "
        f"SEC CIK: {cik_txt}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| Price | {fmt_price(valuation.price)} {valuation.currency or 'USD'} |",
        f"| FCF TTM | {fmt_millions(valuation.ttm.fcf)} million USD |",
        f"| SBC TTM | {fmt_millions(valuation.ttm.sbc)} million USD |",
        f"| FCF after SBC / share (3-year average) | "
        f"{fmt_num(valuation.fcf_after_sbc_ps_3y, 2)} USD |",
        f"| Yield on 3-year average | {fmt_pct(valuation.yield_3y, 2)} |",
    ]
    thresh_bits = []
    for y in yields:
        pct = y * 100
        label = f"{int(round(pct))}%" if abs(pct - round(pct)) < 1e-9 else f"{pct:g}%"
        thresh_bits.append(f"{label} at {fmt_price(valuation.thresholds.get(y))} USD")
    lines.append(f"| Price at target yields | {'; '.join(thresh_bits) or 'n/a'} |")
    lines.append(f"| Split adjustment | {valuation.split_note} |")
    lines.append(f"| Diluted shares, year over year | {fmt_pct(valuation.shares_yoy, 1)} |")
    if valuation.notes:
        lines.append(f"| Notes | {'; '.join(valuation.notes)} |")
    if valuation.outstanding is not None:
        note = valuation.outstanding_note or "shares outstanding"
        lines.append(
            f"| Shares outstanding | {fmt_millions(valuation.outstanding, 2)} million "
            f"({note}) |"
        )
    if valuation.ttm.description:
        lines.append(f"| TTM window | {valuation.ttm.description} |")
    if valuation.ttm.mismatched:
        lines.append(
            "| TTM caveat | "
            + ", ".join(valuation.ttm.mismatched)
            + " not in the same window as operating cash flow — omitted |"
        )
    lines += [
        "",
        "## Annual figures (SEC 10-K, USD millions)",
        "",
        _annual_table(valuation.years),
        "",
        "## Method",
        "",
        "- Free cash flow (FCF) is operating cash flow minus capital expenditure.",
        "- FCF after SBC also subtracts stock-based compensation, which is a real "
        "economic cost even when it is a non-cash line on the cash-flow statement.",
        "- Per-share figures use diluted weighted-average shares from the 10-K, "
        "scaled by any Yahoo Finance split events dated after that 10-K was filed.",
        "- Yield is the 3-year average of FCF after SBC per share, divided by the "
        "latest USD price. Target prices are that average divided by each yield.",
        "- Shares YoY is the change in split-adjusted diluted shares; a negative "
        "number means a net reduction (buybacks).",
        "",
        "## Sources",
        "",
        "- Financials: SEC EDGAR company facts (US GAAP or IFRS XBRL).",
        "- Price and splits: Yahoo Finance chart v8.",
    ]
    if concepts_used:
        used = ", ".join(
            f"{name} `{tag}`" for name, tag in concepts_used.items() if tag
        )
        if used:
            lines += ["", f"XBRL tags used: {used}."]
    lines += [
        "",
        "## Disclaimer",
        "",
        "This output is for research and education only. It is not investment "
        "advice, and it is not an offer to buy or sell any security. Always "
        "read the original filings.",
        "",
    ]
    return "\n".join(lines)


SORT_KEYS = ("ticker", "yield", "fcf_ttm", "sbc_ttm", "shares_yoy")


def sort_rows(
    rows: list[tuple[str, Valuation | None, str | None]],
    sort: str | None,
) -> list[tuple[str, Valuation | None, str | None]]:
    """Sort collected rows; errors and missing values always go last.

    Descending for yield and cash-flow figures (best first), ascending
    for ticker and share-count change (largest buyback first).
    """
    if sort is None:
        return list(rows)
    if sort not in SORT_KEYS:
        raise ValueError(f"unknown sort key: {sort}")
    if sort == "ticker":
        return sorted(rows, key=lambda r: r[0])

    def value(row: tuple[str, Valuation | None, str | None]) -> float | None:
        valuation = row[1]
        if valuation is None or row[2]:
            return None
        if sort == "yield":
            return valuation.yield_3y
        if sort == "fcf_ttm":
            return valuation.ttm.fcf
        if sort == "sbc_ttm":
            return valuation.ttm.sbc
        return valuation.shares_yoy

    descending = sort in ("yield", "fcf_ttm", "sbc_ttm")
    present = [r for r in rows if value(r) is not None]
    missing = [r for r in rows if value(r) is None]
    present.sort(key=lambda r: value(r) or 0.0, reverse=descending)
    return present + missing


def _row_dict(
    ticker: str,
    valuation: Valuation | None,
    error: str | None,
    yields: list[float],
) -> dict:
    if valuation is None or error:
        return {"ticker": ticker, "error": error or "error"}
    return {
        "ticker": ticker,
        "price_usd": valuation.price,
        "currency": valuation.currency,
        "price_time": valuation.price_time,
        "fcf_ttm_usd": valuation.ttm.fcf,
        "sbc_ttm_usd": valuation.ttm.sbc,
        "fcf_after_sbc_ttm_usd": valuation.ttm.fcf_after_sbc,
        "ttm_end": valuation.ttm.end,
        "fcf_after_sbc_ps_3y_usd": valuation.fcf_after_sbc_ps_3y,
        "yield_3y": valuation.yield_3y,
        "thresholds": [
            {"yield": y, "price_usd": valuation.thresholds.get(y)} for y in yields
        ],
        "split_adj": valuation.split_note,
        "shares_yoy": valuation.shares_yoy,
        "notes": list(valuation.notes),
        "error": None,
    }


def summary_json(
    rows: list[tuple[str, Valuation | None, str | None]],
    yields: list[float],
) -> str:
    """Machine-readable summary: one object per ticker."""
    return json.dumps(
        [_row_dict(t, v, e, yields) for t, v, e in rows], indent=2
    ) + "\n"


def summary_csv(
    rows: list[tuple[str, Valuation | None, str | None]],
    yields: list[float],
) -> str:
    """Flat CSV summary for spreadsheets and shell pipelines."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    threshold_cols = [
        f"price_at_{y * 100:g}pct_usd".replace(".", "_") for y in yields
    ]
    writer.writerow(
        [
            "ticker",
            "price_usd",
            "fcf_ttm_usd",
            "sbc_ttm_usd",
            "fcf_after_sbc_ps_3y_usd",
            "yield_3y",
            *threshold_cols,
            "split_adj",
            "shares_yoy",
            "notes",
            "error",
        ]
    )
    for ticker, valuation, error in rows:
        if valuation is None or error:
            writer.writerow(
                [ticker] + [""] * (5 + len(yields)) + ["", "", "", error or "error"]
            )
            continue
        writer.writerow(
            [
                ticker,
                valuation.price,
                valuation.ttm.fcf,
                valuation.ttm.sbc,
                valuation.fcf_after_sbc_ps_3y,
                valuation.yield_3y,
                *[valuation.thresholds.get(y) for y in yields],
                valuation.split_note,
                valuation.shares_yoy,
                "; ".join(valuation.notes),
                "",
            ]
        )
    return buffer.getvalue()
