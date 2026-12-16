"""Disk cache and SEC rate limiter, offline."""

from __future__ import annotations

from fcf_screener.cache import DiskCache, cached_getter, is_sec_url
from fcf_screener.http import RateLimiter


def test_cache_hit_skips_the_network(tmp_path):
    calls = []

    def getter(url, user_agent=""):
        calls.append(url)
        return {"n": len(calls)}

    fetch = cached_getter(getter, DiskCache(tmp_path, ttl_seconds=3600))
    url = "https://data.sec.gov/api/xbrl/companyfacts/CIK0001075531.json"
    assert fetch(url, user_agent="x") == {"n": 1}
    assert fetch(url, user_agent="x") == {"n": 1}
    assert len(calls) == 1


def test_expired_entry_is_refetched(tmp_path):
    now = [1000.0]
    cache = DiskCache(tmp_path, ttl_seconds=60, clock=lambda: now[0])
    url = "https://www.sec.gov/files/company_tickers.json"
    cache.put(url, {"old": True})
    assert cache.get(url) == {"old": True}
    now[0] += 61
    assert cache.get(url) is None


def test_corrupt_entry_is_a_miss_not_an_error(tmp_path):
    cache = DiskCache(tmp_path, ttl_seconds=60)
    url = "https://data.sec.gov/submissions/CIK0001075531.json"
    cache.put(url, {"ok": True})
    for path in tmp_path.glob("*.json"):
        path.write_text("{broken", encoding="utf-8")
    assert cache.get(url) is None


def test_yahoo_urls_are_never_cached(tmp_path):
    calls = []

    def getter(url, user_agent=""):
        calls.append(url)
        return {"n": len(calls)}

    fetch = cached_getter(getter, DiskCache(tmp_path, ttl_seconds=3600))
    url = "https://query1.finance.yahoo.com/v8/finance/chart/BKNG"
    assert not is_sec_url(url)
    assert fetch(url) == {"n": 1}
    assert fetch(url) == {"n": 2}


def test_rate_limiter_enforces_minimum_interval():
    now = [0.0]
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    limiter = RateLimiter(max_per_second=8.0, clock=lambda: now[0], sleep=sleep)
    limiter.acquire()
    limiter.acquire()
    limiter.acquire()
    assert sleeps == [0.125, 0.125]
