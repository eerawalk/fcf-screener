# Contributing to fcf-screener

Contributions are welcome. Please keep the core package free of third-party runtime dependencies (Python 3.10+ standard library only).

## Development setup

```bash
git clone [https://github.com/eerawalk/fcf-screener.git](https://github.com/eerawalk/fcf-screener.git)
cd fcf-screener
python -m venv .venv
source .venv/bin/activate  # Windows: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
