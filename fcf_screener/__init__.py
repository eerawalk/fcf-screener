"""Screen US stocks by free-cash-flow yield after stock-based compensation."""

__version__ = "0.1.0"

from fcf_screener.compute import (
    AnnualRow,
    SplitEvent,
    Valuation,
    apply_split_fallback,
    apply_splits,
    build_annual_rows,
    value_screener,
)

__all__ = [
    "AnnualRow",
    "SplitEvent",
    "Valuation",
    "apply_split_fallback",
    "apply_splits",
    "build_annual_rows",
    "value_screener",
    "__version__",
]
