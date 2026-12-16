# Contributing to fcf-screener

Contributions are welcome. Please keep the core package free of third-party
runtime dependencies (Python 3.10+ standard library only).

## Development setup

```bash
git clone https://github.com/eerawalk/fcf-screener.git
cd fcf-screener
python -m venv .venv
source .venv/bin/activate  # Windows: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

## Running the tests

The test suite is fully offline: SEC and Yahoo responses are replaced by
fixtures and fakes, so no network access or `SEC_USER_AGENT` is needed.

```bash
pytest
```

Please add an offline test for every behavior change. If a change touches
packaging, also verify the distribution builds and that the unpacked sdist
passes the same suite:

```bash
pip install build
python -m build
```

## Ground rules

- **Zero runtime dependencies.** New code uses the Python standard library
  only. Test-only tooling belongs in the `dev` extra.
- **No network in tests.** Inject a fake JSON getter or add a small fixture
  under `tests/fixtures/` instead of calling SEC EDGAR or Yahoo.
- **Fail loudly, never guess.** A failed fetch must surface as an error, not
  as a silently assumed value (for example, unknown split history is not
  "no splits").
- **Public data only.** Do not commit credentials, account data, or anything
  that is not already public.

## Pull request workflow

1. Fork the repository and create a topic branch from `main`
   (for example `fix/split-fetch-errors` or `feat/new-flag`).
2. Make the change, add or update offline tests, and run `pytest`.
3. Open a pull request against `main` describing what changed, why, and how
   you verified it. Link the related issue if there is one.
4. Keep each pull request to one topic; small, reviewable diffs merge faster.

Bug reports and feature requests are welcome as GitHub issues. For security
problems, see [SECURITY.md](SECURITY.md) instead of opening a public issue.
