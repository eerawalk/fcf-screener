# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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

[Unreleased]: https://github.com/eerawalk/fcf-screener/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/eerawalk/fcf-screener/releases/tag/v0.1.0
