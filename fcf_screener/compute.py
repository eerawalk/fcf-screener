"""FCF-after-SBC yield, split adjustment, and price thresholds."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence


DEFAULT_YIELDS: tuple[float, ...] = (0.07, 0.055, 0.035)


@dataclass(frozen=True)
class SplitEvent:
    """A stock split: ``ratio`` is numerator / denominator (25.0 for a 25:1)."""

    date: str
    ratio: float


@dataclass
class AnnualRow:
    """One fiscal year of cash-flow figures, as reported unless adjusted."""

    end: str
    filed: str | None = None
    revenue: float | None = None
    net_income: float | None = None
    ocf: float | None = None
    capex: float | None = None
    sbc: float | None = None
    diluted_shares: float | None = None
    split_factor: float = 1.0

    @property
    def fcf(self) -> float | None:
        if self.ocf is None or self.capex is None:
            return None
        return self.ocf - self.capex

    @property
    def fcf_after_sbc(self) -> float | None:
        if self.fcf is None or self.sbc is None:
            return None
        return self.fcf - self.sbc

    @property
    def shares_adjusted(self) -> float | None:
        if self.diluted_shares is None:
            return None
        return self.diluted_shares * self.split_factor

    @property
    def fcf_after_sbc_ps(self) -> float | None:
        shares = self.shares_adjusted
        if self.fcf_after_sbc is None or not shares:
            return None
        return self.fcf_after_sbc / shares


@dataclass
class TtmWindow:
    end: str | None
    fcf: float | None
    sbc: float | None
    fcf_after_sbc: float | None
    description: str | None
    mismatched: list[str] = field(default_factory=list)


@dataclass
class Valuation:
    price: float | None
    currency: str | None
    price_time: str | None
    ttm: TtmWindow
    fcf_after_sbc_ps_3y: float | None
    yield_3y: float | None
    thresholds: dict[float, float]
    shares_yoy: float | None
    splits: list[SplitEvent]
    split_note: str
    outstanding: float | None
    outstanding_note: str | None
    years: list[AnnualRow]
    # False when the split fetch failed: no factor was inferred and the
    # per-share yield is withheld rather than computed on a guessed base.
    splits_known: bool = True
    # Human-readable warnings (financial-sector SIC, shared multi-class
    # CIK, unverified metadata). Empty means nothing to flag.
    notes: list[str] = field(default_factory=list)


def _clean_factor(factor: float) -> float:
    """Use an integer when the factor is within 1e-6 of a whole number."""
    rounded = round(factor)
    if abs(factor - rounded) < 1e-6:
        return float(rounded)
    return factor


def apply_splits(rows: Sequence[AnnualRow], splits: Sequence[SplitEvent]) -> list[AnnualRow]:
    """Scale reported share counts for splits that occurred after the 10-K was filed.

    Annual diluted shares in XBRL are not restated for later splits. A 25:1
    split after the latest 10-K filing would otherwise leave per-share FCF
    on the old share base while the market price is already post-split.
    """
    out: list[AnnualRow] = []
    for row in rows:
        factor = 1.0
        if row.diluted_shares and row.filed:
            for event in splits:
                if event.date > row.filed:
                    factor *= event.ratio
        split_factor = _clean_factor(factor) if abs(factor - 1.0) > 1e-6 else 1.0
        out.append(
            AnnualRow(
                end=row.end,
                filed=row.filed,
                revenue=row.revenue,
                net_income=row.net_income,
                ocf=row.ocf,
                capex=row.capex,
                sbc=row.sbc,
                diluted_shares=row.diluted_shares,
                split_factor=split_factor,
            )
        )
    return out


def apply_split_fallback(
    rows: Sequence[AnnualRow],
    outstanding: float | None = None,
) -> list[AnnualRow]:
    """When Yahoo has no split events, infer a split from a >1.8x share jump.

    Compares the latest 10-K diluted count to current shares outstanding, then
    walks earlier years the same way. This is a fallback only — a clean 25:1
    can be rounded to the wrong integer if outstanding has already been reduced
    by buybacks, so prefer ``apply_splits`` when events are available.
    """
    if not rows:
        return []
    work = [
        AnnualRow(
            end=r.end,
            filed=r.filed,
            revenue=r.revenue,
            net_income=r.net_income,
            ocf=r.ocf,
            capex=r.capex,
            sbc=r.sbc,
            diluted_shares=r.diluted_shares,
            split_factor=1.0,
        )
        for r in rows
    ]
    factor = 1.0
    last = work[-1]
    if last.diluted_shares and outstanding and outstanding / last.diluted_shares > 1.8:
        factor = float(round(outstanding / last.diluted_shares))
    last.split_factor = factor
    for i in range(len(work) - 2, -1, -1):
        earlier, later = work[i].diluted_shares, work[i + 1].diluted_shares
        if earlier and later and later / (earlier * factor) > 1.8:
            factor *= round(later / (earlier * factor))
        work[i].split_factor = factor
    return work


def adjust_rows(
    rows: Sequence[AnnualRow],
    splits: Sequence[SplitEvent],
    outstanding: float | None = None,
    splits_known: bool = True,
) -> list[AnnualRow]:
    """Apply Yahoo splits when present, otherwise the share-count fallback.

    The inferred fallback is only for a successful fetch that reported no
    split events. When ``splits_known`` is False (the fetch failed), rows
    are returned unadjusted: an inferred factor would be a guess presented
    as a fact.
    """
    if not splits_known:
        return apply_splits(rows, [])
    if splits:
        return apply_splits(rows, splits)
    return apply_split_fallback(rows, outstanding)


def three_year_avg_ps(rows: Sequence[AnnualRow]) -> float | None:
    """Average FCF after SBC per (split-adjusted) share over the last three years."""
    per_share = [r.fcf_after_sbc_ps for r in rows[-3:] if r.fcf_after_sbc_ps is not None]
    if len(per_share) != 3:
        return None
    return sum(per_share) / 3.0


def shares_yoy(rows: Sequence[AnnualRow]) -> float | None:
    """Year-over-year change in split-adjusted diluted shares (negative = reduction)."""
    if len(rows) < 2:
        return None
    earlier, later = rows[-2].shares_adjusted, rows[-1].shares_adjusted
    if not earlier or later is None:
        return None
    return later / earlier - 1.0


def price_thresholds(ps3: float, yields: Sequence[float]) -> dict[float, float]:
    """Price at which a given FCF-after-SBC yield would be reached: ps3 / yield."""
    return {y: ps3 / y for y in yields if y > 0}


def ttm_window(ttm: dict[str, dict[str, Any] | None] | None) -> TtmWindow:
    """FCF TTM and SBC TTM, only when capex (and SBC) share the OCF window."""
    # Imported lazily in the type of ttm values to avoid a circular import.
    empty = TtmWindow(end=None, fcf=None, sbc=None, fcf_after_sbc=None, description=None)
    if not ttm or not ttm.get("ocf"):
        return empty
    ocf = ttm["ocf"]
    window = ocf["end"]
    mismatched: list[str] = []
    capex = ttm.get("capex")
    sbc = ttm.get("sbc")
    if capex is None or capex["end"] != window:
        if capex is not None:
            mismatched.append("capex")
        return TtmWindow(
            end=window,
            fcf=None,
            sbc=None,
            fcf_after_sbc=None,
            description=ocf.get("description"),
            mismatched=mismatched + (["sbc"] if sbc and sbc["end"] != window else []),
        )
    fcf = ocf["val"] - capex["val"]
    sbc_val = None
    fcf_sbc = None
    if sbc is None or sbc["end"] != window:
        if sbc is not None:
            mismatched.append("sbc")
    else:
        sbc_val = sbc["val"]
        fcf_sbc = fcf - sbc_val
    return TtmWindow(
        end=window,
        fcf=fcf,
        sbc=sbc_val,
        fcf_after_sbc=fcf_sbc,
        description=ocf.get("description"),
        mismatched=mismatched,
    )


def split_note(
    rows: Sequence[AnnualRow],
    splits: Sequence[SplitEvent],
    splits_known: bool = True,
) -> str:
    """Short label for the summary table, or 'none' when nothing was applied."""
    if not splits_known:
        return "unknown (split fetch failed)"
    applied = [r for r in rows if abs(r.split_factor - 1.0) > 1e-6]
    if not applied:
        return "none"
    factors = sorted({r.split_factor for r in applied})
    factor_txt = " / ".join(
        f"{int(f)}x" if abs(f - round(f)) < 1e-6 else f"{f:g}x" for f in factors
    )
    if splits:
        dates = ", ".join(
            f"{int(s.ratio)}:1 on {s.date}"
            if abs(s.ratio - round(s.ratio)) < 1e-6
            else f"{s.ratio:g}:1 on {s.date}"
            for s in splits
            if any(s.date > (r.filed or "") for r in applied)
        )
        if dates:
            return f"{factor_txt} ({dates})"
    return f"{factor_txt} (inferred from share-count jump)"


def build_annual_rows(financials: dict) -> list[AnnualRow]:
    """Turn parsed SEC series into up to five annual rows, unadjusted."""
    series_map = financials["series"]
    ocf_annual = series_map["ocf"]["annual"]
    ends = [f["end"] for f in ocf_annual][-5:]
    filed = financials.get("diluted_filed") or {}
    diluted = financials.get("diluted") or {}

    def lookup(name: str, end: str) -> float | None:
        block = series_map.get(name)
        if not block:
            return None
        return {f["end"]: f["val"] for f in block["annual"]}.get(end)

    rows: list[AnnualRow] = []
    for end in ends:
        rows.append(
            AnnualRow(
                end=end,
                filed=filed.get(end),
                revenue=lookup("revenue", end),
                net_income=lookup("net_income", end),
                ocf=lookup("ocf", end),
                capex=lookup("capex", end),
                sbc=lookup("sbc", end),
                diluted_shares=diluted.get(end),
                split_factor=1.0,
            )
        )
    return rows


def value_screener(
    financials: dict,
    price: float | None,
    currency: str | None,
    price_time: str | None,
    splits: Sequence[SplitEvent],
    yields: Sequence[float] = DEFAULT_YIELDS,
    splits_known: bool = True,
    notes: Sequence[str] = (),
) -> Valuation:
    """Compute the split-adjusted 3-year FCF-after-SBC yield and thresholds.

    With ``splits_known=False`` the split history could not be fetched, so
    no factor is inferred and the per-share average, yield, thresholds and
    share-count change are withheld (``None`` / empty) instead of being
    computed on a possibly pre-split share base.
    """
    raw_rows = build_annual_rows(financials)
    rows = adjust_rows(
        raw_rows, splits, financials.get("outstanding"), splits_known=splits_known
    )
    ps3 = three_year_avg_ps(rows) if splits_known else None
    y3 = None
    thresholds: dict[float, float] = {}
    if ps3 is not None and price and currency == "USD":
        y3 = ps3 / price
        thresholds = price_thresholds(ps3, yields)
    return Valuation(
        price=price,
        currency=currency,
        price_time=price_time,
        ttm=ttm_window(financials.get("ttm")),
        fcf_after_sbc_ps_3y=ps3,
        yield_3y=y3,
        thresholds=thresholds,
        shares_yoy=shares_yoy(rows) if splits_known else None,
        splits=list(splits),
        split_note=split_note(rows, splits, splits_known=splits_known),
        outstanding=financials.get("outstanding"),
        outstanding_note=financials.get("outstanding_note"),
        years=rows,
        splits_known=splits_known,
        notes=list(notes),
    )

