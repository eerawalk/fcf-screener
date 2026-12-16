# fcf-screener

A small command-line tool that screens US-listed companies by **free-cash-flow (FCF) yield after stock-based compensation (SBC)**, with **share counts adjusted for later stock splits**.

It reads only public data: financials from the [SEC EDGAR company facts](https://www.sec.gov/search-filings) XBRL API, and prices plus split events from [Yahoo Finance chart v8](https://query1.finance.yahoo.com). There are no runtime dependencies beyond the Python 3.10 standard library.

This project is for research and education. It is **not investment advice**.

## Why FCF after SBC, and why adjust for splits

Operating cash flow minus capex (FCF) is a useful cash-generation measure, but it still ignores stock-based compensation. SBC is a real economic cost: it dilutes existing owners even when it never appears as a cash outflow. Subtracting it gives a stricter per-share yield.

Share counts in a 10-K are **not restated** after a later split. If you then divide that old per-share FCF by a post-split market price, the yield blows up.

**Worked example — Booking Holdings (BKNG), 25:1 split on 2026-04-06.** The FY2025 10-K was filed on 2026-02-18, before the split. Diluted shares in that filing were still on the pre-split base. At a post-split price of $150.50, an unadjusted 3-year average of FCF after SBC per share produced a **bogus 144% yield**. Once the Yahoo chart v8 split event is applied to filings dated before 2026-04-06, the same filings give **$8.68 per share** and a **5.77% yield**. The 7% / 5.5% / 3.5% price thresholds move from thousands of dollars per share to **$123.98 / $157.79 / $247.95**. This case is covered by an offline unit test.

## Install

Requires Python 3.10 or newer.

```bash
git clone https://github.com/eerawalk/fcf-screener.git
cd fcf-screener
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell:
# .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

You can also run the package from a checkout without installing it, by setting `PYTHONPATH` to the repository root.

## Usage

The SEC requires a contact User-Agent on every request. Prefer a name plus email; identifiers that look like a bot are often rejected with HTTP 403.

```bash
# Linux/macOS
export SEC_USER_AGENT="Your Name you@example.com"

# Windows PowerShell
# $env:SEC_USER_AGENT = "Your Name you@example.com"

python -m fcf_screener BKNG MSFT GOOGL
```

Write a markdown report for each ticker:

```bash
python -m fcf_screener BKNG MSFT --out ./reports
```

Choose different yield hurdles (values are percentage points; `7` means 7%):

```bash
python -m fcf_screener BKNG --yields 8,6,4
```

Screen a watchlist file (one ticker per line, `#` comments ignored), sort
the result, and export it for a spreadsheet or another tool:

```bash
python -m fcf_screener --file watchlist.txt --sort yield --format csv > screen.csv
python -m fcf_screener BKNG MSFT GOOGL --format json --sort yield
```

SEC responses are cached on disk for 24 hours by default
(`~/.cache/fcf-screener`; `--cache-ttl HOURS`, `--cache-dir DIR`,
`--no-cache` to bypass), and SEC requests are throttled to 8 per second,
below the SEC fair-access ceiling. Yahoo prices and split events are always
fetched live.

The summary table columns are: price, FCF trailing-twelve-months (TTM), SBC TTM, 3-year average of FCF after SBC per split-adjusted diluted share, the resulting yield, the price at each target yield, the split adjustment, the year-over-year change in diluted shares (a negative figure is a net reduction), and notes flagging financial-sector SIC codes (6000-6999) and multi-class CIKs.

## Example (live run, 2026-12-05)

Command: `python -m fcf_screener BKNG MSFT GOOGL`

Prices are from Yahoo chart v8 as of 2026-12-04 21:00 UTC. The table was generated on 2026-12-05 at 18:40 UTC.

| Ticker | Price (USD) | FCF TTM (USD m) | SBC TTM (USD m) | FCF after SBC / sh, 3y avg (USD) | Yield | Price @ 7% | Price @ 5.5% | Price @ 3.5% | Split adj. | Shares YoY |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BKNG | 150.50 | 9,237.0 | 590.0 | 8.68 | 5.77% | 123.98 | 157.79 | 247.95 | 25x (25:1 on 2026-04-06) | -4.2% |
| MSFT | 450.00 | 59,957.0 | 12,556.0 | 7.93 | 1.76% | 113.30 | 144.20 | 226.59 | none | -0.2% |
| GOOGL | 285.39 | 19,747.0 | 30,409.0 | 3.89 | 1.36% | 55.54 | 70.68 | 111.07 | none | -1.7% |

BKNG in this run matches the split case above: without the 25:1 adjustment the yield would have been 144%.

## How it works

- **FCF** = operating cash flow minus capital expenditure.
- **FCF after SBC** = FCF minus stock-based compensation.
- **TTM** = last reported fiscal year, plus year-to-date in the latest 10-Q, minus year-to-date for the same period a year earlier. Capex and SBC are used only when they share that same window.
- **Split adjustment.** Yahoo `events=splits` are applied to a fiscal year's diluted share count when the split date is after that 10-K's filing date. If a successful Yahoo fetch returns no events, a fallback infers a split from a greater-than-1.8x jump in shares (including versus current shares outstanding). Prefer the Yahoo events: buybacks after a split can make the fallback round to the wrong integer. If the split fetch itself fails, that ticker is reported as an error instead of guessing a factor.
- **Warnings.** The issuer's SIC code and ticker list come from SEC submissions metadata. Financials (SIC 6000-6999) and multi-class CIKs (for example GOOG / GOOGL sharing one CIK) are flagged in the `Notes` column instead of being left to the limitations section.
- **Yield** = 3-year average of FCF after SBC per (adjusted) diluted share, divided by the latest USD price. Target prices are that average divided by each hurdle (default 7%, 5.5%, 3.5%).

## Tests

Tests are offline. They use small JSON fixtures, including the BKNG 25:1 case (144% unadjusted vs about 5.8% adjusted).

```bash
pip install pytest
pytest
```

A GitHub Actions workflow runs the same suite on Python 3.10, 3.12 and 3.13.

## Limitations

- Only companies that file 10-K / 10-Q (or 20-F / 40-F) with the SEC are supported. Non-US listings are out of scope.
- FCF after SBC is one cash-based lens, not a complete valuation. It can be a poor fit for banks, insurers, and other firms whose operating cash flow mixes with the balance sheet.
- Multi-class share structures (for example GOOGL / GOOG) share one CIK; share counts and yields should be read with that in mind.
- Yahoo prices and SEC XBRL tags can be late, restated, or mapped inconsistently across years. Always check the original filing.
- This is not a recommendation to buy or sell any security, and it is not a substitute for reading filings or doing your own work.

## License

MIT. Copyright 2026 [eerawalk](https://github.com/eerawalk).
