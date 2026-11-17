"""M6.7.6 B6：API 展示缓存身份迁移（键、信封、旧键隔离）。"""

from __future__ import annotations

import threading
from datetime import date, datetime, timedelta

import pytest

from app.api import admin as admin_api
from app.api import etf as etf_api
from app.api import patterns as patterns_api
from app.services.trend_engine import api_cache_runtime as api_cache
from app.services.trend_engine.historical_api_cache import CacheIdentityError


def _key(**overrides) -> str:
    base = dict(
        endpoint_id="patterns.track",
        params={"cohorts": 30, "top": 50},
        dataset_fingerprint="2026-11-17|2026-11-17",
    )
    base.update(overrides)
    return api_cache.display_cache_key(**base)


# ---------------------------------------------------------------- 键身份


def test_key_is_deterministic_and_param_order_insensitive() -> None:
    a = api_cache.display_cache_key("x.track", {"a": 1, "b": 2})
    b = api_cache.display_cache_key("x.track", {"b": 2, "a": 1})
    assert a == b
    assert a.startswith("m675-api-cache-1:")


def test_key_changes_with_dataset_date() -> None:
    assert _key(dataset_fingerprint="2026-11-16|2026-11-16") != _key()


def test_key_changes_with_endpoint_and_params() -> None:
    assert _key(endpoint_id="patterns.standing") != _key()
    assert _key(params={"cohorts": 10, "top": 50}) != _key()


def test_key_changes_with_timezone() -> None:
    assert _key(timezone_name="UTC") != _key()


def test_current_and_historical_keys_never_share_namespace() -> None:
    current = api_cache.display_cache_key("market.overview", {"symbol": "600519"})
    raw = api_cache.display_cache_key(
        "market.overview", {"symbol": "600519"}, query_mode="HISTORICAL_RAW_DISPLAY", as_of=date(2026, 11, 17)
    )
    assert current != raw


def test_historical_raw_uses_no_revision_marker_but_pit_requires_revision() -> None:
    raw = api_cache.display_cache_key(
        "market.overview", {}, query_mode="HISTORICAL_RAW_DISPLAY", as_of=date(2026, 11, 17)
    )
    assert raw.startswith("m675-api-cache-1:")
    with pytest.raises(CacheIdentityError):
        api_cache.display_cache_key(
            "market.overview",
            {},
            query_mode="HISTORICAL_PIT_DISPLAY",
            as_of=date(2026, 11, 17),
        )


def test_pit_identity_requires_revision_and_known_at() -> None:
    with pytest.raises(api_cache.CacheEnvelopeError):
        api_cache.require_identity_for_pit(None, "2026-11-17T15:00:00+08:00")
    with pytest.raises(api_cache.CacheEnvelopeError):
        api_cache.require_identity_for_pit("rev-1", None)
    api_cache.require_identity_for_pit("rev-1", "2026-11-17T15:00:00+08:00")


def test_key_differs_by_revision_and_price_domain() -> None:
    params = {"symbol": "600519"}
    base = api_cache.display_cache_key(
        "x.hist", params, query_mode="HISTORICAL_RAW_DISPLAY", as_of=date(2026, 11, 17), data_revision="rev-1"
    )
    other_rev = api_cache.display_cache_key(
        "x.hist", params, query_mode="HISTORICAL_RAW_DISPLAY", as_of=date(2026, 11, 17), data_revision="rev-2"
    )
    other_domain = api_cache.display_cache_key(
        "x.hist",
        params,
        query_mode="HISTORICAL_RAW_DISPLAY",
        as_of=date(2026, 11, 17),
        data_revision="rev-1",
        price_domain="VERIFIED_QFQ",
    )
    assert base != other_rev
    assert base != other_domain


def test_cross_symbol_does_not_contaminate() -> None:
    key_a = api_cache.display_cache_key("x", {"symbol": "600519"})
    key_b = api_cache.display_cache_key("x", {"symbol": "000001"})
    entries = {key_a: api_cache.wrap_cache_value(key_a, "A", query_mode="CURRENT_SNAPSHOT_ONLY")}
    valid, value = api_cache.unwrap_cache_value(
        entries.get(key_b), key=key_b, query_mode="CURRENT_SNAPSHOT_ONLY"
    )
    assert valid is False
    assert value is None


# ---------------------------------------------------------------- 信封


def test_envelope_roundtrip() -> None:
    key = _key()
    entry = api_cache.wrap_cache_value(key, {"rows": [1, 2]}, query_mode="CURRENT_SNAPSHOT_ONLY")
    valid, value = api_cache.unwrap_cache_value(
        entry, key=key, query_mode="CURRENT_SNAPSHOT_ONLY"
    )
    assert valid is True
    assert value == {"rows": [1, 2]}


def test_legacy_value_and_schema_mismatch_are_misses() -> None:
    key = _key()
    assert api_cache.unwrap_cache_value(("old", object()), key=key, query_mode="CURRENT_SNAPSHOT_ONLY") == (False, None)
    stale = {"schema_version": "m676-cache-value-0", "key": key, "query_mode": "CURRENT_SNAPSHOT_ONLY", "value": 1}
    assert api_cache.unwrap_cache_value(stale, key=key, query_mode="CURRENT_SNAPSHOT_ONLY") == (False, None)


def test_key_or_mode_mismatch_is_miss() -> None:
    key = _key()
    entry = api_cache.wrap_cache_value(key, 1, query_mode="CURRENT_SNAPSHOT_ONLY")
    assert api_cache.unwrap_cache_value(entry, key="other", query_mode="CURRENT_SNAPSHOT_ONLY") == (False, None)
    assert api_cache.unwrap_cache_value(entry, key=key, query_mode="HISTORICAL_RAW_DISPLAY") == (False, None)


def test_missing_value_field_is_miss() -> None:
    key = _key()
    entry = {"schema_version": api_cache.CACHE_VALUE_SCHEMA, "key": key, "query_mode": "CURRENT_SNAPSHOT_ONLY"}
    assert api_cache.unwrap_cache_value(entry, key=key, query_mode="CURRENT_SNAPSHOT_ONLY") == (False, None)


# ---------------------------------------------------------------- 真实缓存接线


def test_patterns_cache_hit_and_legacy_miss() -> None:
    key = patterns_api._track_cache_key("patterns.track", {"cohorts": 30}, (None, None))
    patterns_api._TRACK_CACHE.set(key, "legacy-value")
    assert patterns_api._track_cache_get(key) is None
    patterns_api._track_cache_set(key, "fresh-value")
    assert patterns_api._track_cache_get(key) == "fresh-value"


def test_etf_cached_rebuilds_on_corrupt_entry(monkeypatch) -> None:
    calls: list[int] = []
    etf_api._track_cache.clear()
    try:
        first = etf_api._cached("etf.track:test", lambda: calls.append(1) or {"v": 1})
        second = etf_api._cached("etf.track:test", lambda: calls.append(1) or {"v": 2})
        assert first == second == {"v": 1}
        assert len(calls) == 1
        # 旧格式值 → 视为 miss 并重算
        etf_api._track_cache["etf.track:test"] = (datetime.now(), "legacy")
        third = etf_api._cached("etf.track:test", lambda: calls.append(1) or {"v": 3})
        assert third == {"v": 3}
        assert len(calls) == 2
    finally:
        etf_api._track_cache.clear()


def test_admin_coverage_cache_ignores_legacy_tuple(monkeypatch) -> None:
    admin_api._coverage_cache = (datetime.now(), "legacy-not-a-dict")
    monkeypatch.setattr(admin_api, "_coverage", lambda *args, **kwargs: "row")
    rows = admin_api._coverage_all(None)
    assert rows == ["row"] * 7
    stamp, entry = admin_api._coverage_cache
    assert stamp is not None
    valid, cached = api_cache.unwrap_cache_value(
        entry, key=admin_api._COVERAGE_KEY, query_mode="CURRENT_SNAPSHOT_ONLY"
    )
    assert valid is True
    assert cached == ["row"] * 7


def test_concurrent_writes_do_not_cross_contaminate(monkeypatch) -> None:
    etf_api._track_cache.clear()
    errors: list[str] = []

    def worker(symbol: str) -> None:
        try:
            for index in range(50):
                key = api_cache.display_cache_key("x.symbol", {"symbol": symbol, "i": index})
                value = f"{symbol}-{index}"
                etf_api._track_cache[key] = (datetime.now(), api_cache.wrap_cache_value(key, value, query_mode="CURRENT_SNAPSHOT_ONLY"))
            for index in range(50):
                key = api_cache.display_cache_key("x.symbol", {"symbol": symbol, "i": index})
                valid, value = api_cache.unwrap_cache_value(
                    etf_api._track_cache[key][1], key=key, query_mode="CURRENT_SNAPSHOT_ONLY"
                )
                if not valid or value != f"{symbol}-{index}":
                    errors.append(f"{symbol}-{index}")
        finally:
            pass

    threads = [threading.Thread(target=worker, args=(code,)) for code in ("600519", "000001")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    etf_api._track_cache.clear()


def test_ttl_is_not_a_substitute_for_identity() -> None:
    """同样参数但不同数据日必须换键，即使 TTL 还没到期。"""
    key_today = etf_api.api_cache.display_cache_key("etf.track", {"days": 5}, dataset_fingerprint="2026-11-17|2026-11-17")
    key_yesterday = etf_api.api_cache.display_cache_key("etf.track", {"days": 5}, dataset_fingerprint="2026-11-16|2026-11-16")
    assert key_today != key_yesterday
    entry = api_cache.wrap_cache_value(key_yesterday, "old", query_mode="CURRENT_SNAPSHOT_ONLY")
    assert api_cache.unwrap_cache_value(entry, key=key_today, query_mode="CURRENT_SNAPSHOT_ONLY") == (False, None)


def test_cache_key_stable_across_processes() -> None:
    """两个“进程”各自构造键必须一致（纯函数、无随机/时间依赖）。"""
    one = api_cache.display_cache_key("x", {"symbol": "600519"}, dataset_fingerprint="2026-11-17")
    two = api_cache.display_cache_key("x", {"symbol": "600519"}, dataset_fingerprint="2026-11-17")
    assert one == two
    assert len(one.split(":", 1)[1]) == 64


def test_invalidation_clears_entry(monkeypatch) -> None:
    admin_api._coverage_cache = (datetime.now() - timedelta(minutes=30), {"legacy": True})
    calls: list[int] = []
    monkeypatch.setattr(admin_api, "_coverage", lambda *args, **kwargs: calls.append(1) or "row")
    admin_api._coverage_all(None)
    assert admin_api._coverage_cache[1]["schema_version"] == api_cache.CACHE_VALUE_SCHEMA
    admin_api._invalidate_coverage_cache()
    assert admin_api._coverage_cache is None
