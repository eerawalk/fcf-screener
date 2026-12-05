"""Markdown tables for the CLI and for --out per-ticker files."""

from __future__ import annotations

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
    ]
    align = ["---"] + ["---:"] * (len(header) - 1)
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
            cells += [error or "error", "n/a"]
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
