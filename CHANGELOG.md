# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-16

### Added

- `--format {table,csv,json}` structured output and `--sort
  {ticker,yield,fcf_ttm,sbc_ttm,shares_yoy}` row ordering for piping into
  spreadsheets and other CLI tools.
- `--file` watchlist support: one ticker per line, blank lines and `#`
  comments ignored, combinable with positional tickers.
- On-disk cache for SEC responses (`~/.cache/fcf-screener`, 24-hour TTL by
  default; `--cache-dir`, `--cache-ttl`, `--no-cache`). Yahoo prices and
  split events are never cached.
- SEC rate limiting at 8 requests/second, safely below the SEC fair-access
  ceiling of 10 requests/second.
- `Notes` warnings in the table, CSV/JSON output, and per-ticker reports:
  financial-sector SIC codes (6000-6999) and multi-class CIKs (including
  two requested tickers sharing one CIK) are flagged automatically.
- Community files: code of conduct, issue forms, pull request template,
  and a manual PyPI trusted-publishing workflow.

### Fixed

- A failed Yahoo split fetch is now reported as a clean per-ticker error
  instead of silently falling back to an inferred split factor; confirmed
  "no split events" remains the only empty-list case.
- `annual_facts` only accepts annual-report forms (`10-K`, `20-F`, `40-F`,
  including amendments), so a 12-month comparative `10-Q` fact is never
  treated as a fiscal year.
- `--yields` rejects `nan`/`inf`; `--out` report filenames are sanitized
  against path traversal and an existing file as `--out` is a clean error.
- The sdist now includes `tests/fixtures/`; Python 3.13 is tested in CI;
  license metadata uses the SPDX expression with no deprecation warnings.

## [0.1.0] - 2026-12-05

### Added

- Initial public release.
- Command-line screener for US-listed companies by free-cash-flow yield after
  stock-based compensation, using SEC EDGAR company-facts XBRL data.
- Share counts adjusted for stock splits that occurred after a 10-K was
  filed, using Yahoo Finance chart v8 split events, with a share-count
  fallback when Yahoo reports no events.
- Trailing-twelve-month FCF and SBC windows built from the last fiscal year
  plus year-to-date figures.
- Price thresholds at configurable target yields (default 7%, 5.5%, 3.5%).
- Optional per-ticker Markdown reports written with `--out`.
- Offline `pytest` suite with JSON fixtures, including the Booking Holdings
  25:1 split case.
- Zero third-party runtime dependencies (Python 3.10+ standard library only).

[Unreleased]: https://github.com/eerawalk/fcf-screener/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/eerawalk/fcf-screener/releases/tag/v0.2.0
[0.1.0]: https://github.com/eerawalk/fcf-screener/releases/tag/v0.1.0
