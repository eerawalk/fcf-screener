"""SEC EDGAR helpers: ticker-to-CIK map and companyfacts XBRL parsing."""

from __future__ import annotations

import os
import time
from datetime import date, datetime, timedelta
from typing import Any, Callable, Iterable

JsonGetter = Callable[..., Any]

COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"

# Concepts tried in order. A later tag may fill a year that the primary tag
# dropped when the filer changed its XBRL mapping.
CONCEPTS: dict[str, list[str]] = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenuesNetOfInterestExpense",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "ocf": [
        "NetCashProvidedByUsedInOperatingActivities",
        "_OCF_CONTINUING_PLUS_DISCONTINUED",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsForCapitalImprovements",
        "PaymentsToAcquireOtherPropertyPlantAndEquipment",
    ],
    "sbc": [
        "ShareBasedCompensation",
        "AllocatedShareBasedCompensationExpense",
    ],
}

SHARES_CONCEPT = "WeightedAverageNumberOfDilutedSharesOutstanding"
OUTSTANDING_CONCEPT = "EntityCommonStockSharesOutstanding"

# Some issuers list a class ticker (GOOGL) and a second class (GOOG) under
# the same CIK. Look up every alias when the map has only one of them.
TICKER_ALIASES: dict[str, list[str]] = {
    "GOOGL": ["GOOGL", "GOOG"],
    "GOOG": ["GOOG", "GOOGL"],
}


class SecConfigError(RuntimeError):
    """Raised when the SEC User-Agent is missing or unusable."""


def require_user_agent(value: str | None = None) -> str:
    """Return the SEC User-Agent, or raise a short setup error."""
    ua = (value if value is not None else os.environ.get("SEC_USER_AGENT", "")).strip()
    if not ua:
        raise SecConfigError(
            "Set the SEC_USER_AGENT environment variable to a contact string, "
            "for example: 'Your Name you@example.com'. "
            "The SEC requires this on every request."
        )
    return ua


def load_ticker_ciks(get_json: JsonGetter, user_agent: str) -> dict[str, int]:
    """Map ticker (upper case) to CIK from the SEC company_tickers file."""
    raw = get_json(COMPANY_TICKERS_URL, user_agent=user_agent)
    out: dict[str, int] = {}
    for row in raw.values():
        ticker = str(row.get("ticker") or "").upper()
        cik = row.get("cik_str")
        if ticker and cik is not None:
            out[ticker] = int(cik)
    return out


def resolve_cik(ticker: str, ciks: dict[str, int]) -> int | None:
    """Resolve a ticker to a CIK, trying known class aliases."""
    key = ticker.upper()
    for alias in TICKER_ALIASES.get(key, [key]):
        if alias in ciks:
            return ciks[alias]
    return None


def fetch_companyfacts(cik: int, get_json: JsonGetter, user_agent: str) -> dict[str, Any]:
    """Download companyfacts XBRL for one CIK (polite pause before the call)."""
    time.sleep(0.15)
    return get_json(COMPANYFACTS_URL.format(cik=cik), user_agent=user_agent)


def _as_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def duration_days(fact: dict[str, Any]) -> int | None:
    start = fact.get("start")
    end = fact.get("end")
    if not start or not end:
        return None
    return (_as_date(end) - _as_date(start)).days


ANNUAL_FORMS = ("10-K", "20-F", "40-F")


def _accepted_form(fact: dict[str, Any]) -> bool:
    form = str(fact.get("form") or "")
    return form.startswith(("10-K", "10-Q", "20-F", "40-F"))


def _is_annual_form(fact: dict[str, Any]) -> bool:
    """True only for annual reports (including ``/A`` amendments).

    A 10-Q can carry a 12-month comparative fact; that is not a fiscal
    year and must never be treated as one.
    """
    form = str(fact.get("form") or "")
    return form in ANNUAL_FORMS or form.removesuffix("/A") in ANNUAL_FORMS


def facts_for(companyfacts: dict[str, Any], concept: str, unit: str) -> list[dict[str, Any]]:
    """Return duration/instant facts for a US-GAAP or IFRS concept.

    The synthetic tag ``_OCF_CONTINUING_PLUS_DISCONTINUED`` is the sum of
    continuing and discontinued operating cash flow for matching periods.
    """
    if concept == "_OCF_CONTINUING_PLUS_DISCONTINUED":
        continuing = facts_for(
            companyfacts,
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
            unit,
        )
        discontinued = facts_for(
            companyfacts,
            "CashProvidedByUsedInOperatingActivitiesDiscontinuedOperations",
            unit,
        )
        by_key = {
            (f.get("start"), f.get("end"), f.get("accn")): dict(f) for f in continuing
        }
        out: list[dict[str, Any]] = []
        for fact in discontinued:
            key = (fact.get("start"), fact.get("end"), fact.get("accn"))
            if key not in by_key:
                continue
            merged = dict(by_key[key])
            merged["val"] = by_key[key]["val"] + fact["val"]
            out.append(merged)
        return out

    for taxonomy in ("us-gaap", "ifrs-full"):
        node = (
            companyfacts.get("facts", {}).get(taxonomy, {}).get(concept) or {}
        )
        units = node.get("units", {})
        if unit in units:
            return [f for f in units[unit] if _accepted_form(f)]
    return []


def annual_facts(facts: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep one ~12-month annual-report fact per period end (latest wins).

    Only ``10-K`` / ``20-F`` / ``40-F`` facts count (amendments included);
    a 12-month comparative fact from a ``10-Q`` is ignored.
    """
    by_end: dict[str, dict[str, Any]] = {}
    for fact in facts:
        if not _is_annual_form(fact):
            continue
        days = duration_days(fact)
        if days is None or not 350 <= days <= 380:
            continue
        end = fact["end"]
        if end not in by_end or fact["filed"] > by_end[end]["filed"]:
            by_end[end] = fact
    return [by_end[k] for k in sorted(by_end)]


def series(companyfacts: dict[str, Any], keys: list[str], unit: str = "USD") -> dict[str, Any] | None:
    """Pick the concept with the newest annual year; fill earlier gaps from others."""
    best: dict[str, Any] | None = None
    others: list[list[dict[str, Any]]] = []
    pools: list[tuple[str, list[dict[str, Any]]]] = []
    for key in keys:
        all_facts = facts_for(companyfacts, key, unit)
        if all_facts:
            pools.append((key, all_facts))
        yearly = annual_facts(all_facts)
        if not yearly:
            continue
        others.append(yearly)
        if best is None or yearly[-1]["end"] > best["annual"][-1]["end"]:
            best = {"concept": key, "annual": yearly, "all": all_facts}
    if best is None:
        return None
    by_end = {f["end"]: f for f in best["annual"]}
    for yearly in others:
        for fact in yearly:
            by_end.setdefault(fact["end"], fact)
    best["annual"] = [by_end[k] for k in sorted(by_end)]
    best["pools"] = pools
    return best


def ttm(series_data: dict[str, Any]) -> dict[str, Any]:
    """TTM = last annual + current year-to-date - year-to-date a year earlier."""
    last = series_data["annual"][-1]
    out: dict[str, Any] = {
        "val": last["val"],
        "end": last["end"],
        "description": f"fiscal year ended {last['end']} (annual report)",
        "ytd": None,
    }
    pools = series_data.get("pools") or [(series_data["concept"], series_data["all"])]
    best: dict[str, Any] | None = None
    for concept, all_facts in pools:
        quarterly = [
            f
            for f in all_facts
            if str(f.get("form") or "").startswith("10-Q")
            and duration_days(f)
            and 80 <= duration_days(f) <= 300
            and _as_date(f["end"]) > _as_date(last["end"])
        ]
        if not quarterly:
            continue
        cur_end = max(f["end"] for f in quarterly)
        current = max(
            (f for f in quarterly if f["end"] == cur_end),
            key=lambda f: (duration_days(f) or 0, f["filed"]),
        )
        target = _as_date(current["end"]) - timedelta(days=365)
        previous = [
            f
            for f in all_facts
            if f.get("start")
            and abs((_as_date(f["end"]) - target).days) <= 10
            and abs((duration_days(f) or 0) - (duration_days(current) or 0)) <= 10
        ]
        if not previous:
            continue
        prior = max(previous, key=lambda f: f["filed"])
        if best is None or current["end"] > best["current"]["end"]:
            best = {"concept": concept, "current": current, "prior": prior}
    if best is None:
        return out
    current, prior = best["current"], best["prior"]
    description = (
        f"TTM to {current['end']} "
        f"(FY {last['end']} + YTD - YTD a year earlier)"
    )
    if best["concept"] != series_data["concept"]:
        description += f", YTD from `{best['concept']}`"
    out.update(
        val=last["val"] + current["val"] - prior["val"],
        end=current["end"],
        description=description,
        ytd={
            "current": current["val"],
            "prior": prior["val"],
            "end": current["end"],
            "days": duration_days(current),
        },
    )
    return out


def shares_outstanding(companyfacts: dict[str, Any]) -> tuple[float | None, str | None]:
    """Cover-page shares outstanding, with a diluted-quarterly fallback.

    Prefers the cover-page DEI figure. Falls back to diluted weighted-average
    shares from the latest quarter when the cover page is missing, stale, or
    clearly larger than the diluted share count (shares reserved outside EPS).
    """
    quarterly = [
        f
        for f in facts_for(companyfacts, SHARES_CONCEPT, "shares")
        if duration_days(f) and duration_days(f) <= 100
    ]
    latest_q = max(quarterly, key=lambda f: (f["end"], f["filed"])) if quarterly else None

    raw = (
        companyfacts.get("facts", {})
        .get("dei", {})
        .get(OUTSTANDING_CONCEPT, {})
        .get("units", {})
        .get("shares", [])
    )
    cover = None
    if raw:
        accn = max(raw, key=lambda f: (f["filed"], f["end"]))["accn"]
        selected = [f for f in raw if f["accn"] == accn]
        end = max(f["end"] for f in selected)
        cover = {
            "val": sum(f["val"] for f in selected if f["end"] == end),
            "end": end,
            "filed": max(f["filed"] for f in selected if f["end"] == end),
        }

    if cover is None:
        if latest_q is None:
            return None, None
        return latest_q["val"], f"diluted shares for the quarter ended {latest_q['end']} (no cover page)"

    if latest_q is not None:
        # Compare filing dates, not period ends: a cover-page end date can lag.
        if (_as_date(latest_q["filed"]) - _as_date(cover["filed"])).days > 200:
            return latest_q["val"], (
                f"diluted shares for the quarter ended {latest_q['end']} "
                f"(cover page {cover['end']} is stale)"
            )
        if cover["val"] > latest_q["val"] * 1.03:
            return latest_q["val"], (
                f"diluted shares for the quarter ended {latest_q['end']} "
                f"(cover page {cover['end']} looks high vs EPS share count)"
            )

    return cover["val"], f"cover page {cover['end']}"


def parse_financials(companyfacts: dict[str, Any]) -> dict[str, Any] | None:
    """Build concept series, TTM windows, diluted shares, and outstanding shares."""
    series_map = {name: series(companyfacts, keys) for name, keys in CONCEPTS.items()}
    if not series_map["ocf"]:
        return None
    diluted = annual_facts(facts_for(companyfacts, SHARES_CONCEPT, "shares"))
    outstanding, outstanding_note = shares_outstanding(companyfacts)
    return {
        "entity": companyfacts.get("entityName"),
        "series": series_map,
        "ttm": {name: (ttm(s) if s else None) for name, s in series_map.items()},
        "diluted": {f["end"]: f["val"] for f in diluted},
        "diluted_filed": {f["end"]: f["filed"] for f in diluted},
        "outstanding": outstanding,
        "outstanding_note": outstanding_note,
        "concepts_used": {
            name: (s["concept"] if s else None) for name, s in series_map.items()
        },
    }


def fetch_submissions(cik: int, get_json: JsonGetter, user_agent: str) -> dict[str, Any]:
    """Download the SEC submissions metadata for one CIK (SIC, tickers)."""
    time.sleep(0.15)
    return get_json(SUBMISSIONS_URL.format(cik=cik), user_agent=user_agent)


def issuer_notes(payload: dict[str, Any], symbol: str) -> list[str]:
    """Warnings from submissions metadata: financial SIC, multi-class CIK.

    FCF after SBC is misleading for banks and insurers (SIC 6000-6999),
    where operating cash flow mixes with balance-sheet items. A CIK that
    covers several tickers (for example GOOG and GOOGL) means share counts
    are shared across classes and must be read with that in mind.
    """
    notes: list[str] = []
    sic_raw = str(payload.get("sic") or "").strip()
    if sic_raw.isdigit() and 6000 <= int(sic_raw) <= 6999:
        description = str(payload.get("sicDescription") or "").strip()
        label = f"SIC {sic_raw}: Financial"
        if description:
            label += f" ({description})"
        label += " - FCF after SBC can mislead for financials"
        notes.append(label)
    tickers = [str(t).upper() for t in (payload.get("tickers") or []) if t]
    others = [t for t in tickers if t != symbol.upper()]
    if others:
        notes.append(
            "multi-class CIK, also covers " + ", ".join(sorted(others))
        )
    return notes
