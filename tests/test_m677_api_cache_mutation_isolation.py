"""M6.7.7 B5：API 缓存变更隔离（旧格式/键/日期/符号/模式）。"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from app.api import anomaly_map, auction, market, patterns, stock
from app.services.trend_engine import api_cache_runtime as api_cache

TODAY = date(2026, 11, 17)


def test_old_format_values_are_misses_everywhere() -> None:
    key = api_cache.display_cache_key("x", {"symbol": "600519"})
    legacy_values = [("old", object()), "raw", {"value": 1}]
    for legacy in legacy_values:
        assert api_cache.unwrap_cache_value(
            legacy, key=key, query_mode=api_cache.CURRENT_SNAPSHOT_ONLY
        ) == (False, None)


def test_key_and_mode_mismatch_is_miss() -> None:
    key = api_cache.display_cache_key("x", {"symbol": "600519"})
    other = api_cache.display_cache_key("x", {"symbol": "000001"})
    entry = api_cache.wrap_cache_value(key, {"rows": 1}, query_mode=api_cache.CURRENT_SNAPSHOT_ONLY)
    assert api_cache.unwrap_cache_value(entry, key=other, query_mode=api_cache.CURRENT_SNAPSHOT_ONLY) == (
        False,
        None,
    )
    assert api_cache.unwrap_cache_value(
        entry, key=key, query_mode=api_cache.HISTORICAL_RAW_DISPLAY
    ) == (False, None)


def test_stock_news_legacy_tuple_key_is_ignored() -> None:
    stock._news_cache.clear()
    try:
        stock._news_cache[("600519", 20)] = (datetime.now(), "legacy")
        key = api_cache.display_cache_key("stock.news", {"code": "600519", "limit": 20})
        assert stock._news_cache.get(key) is None
    finally:
        stock._news_cache.clear()


def test_auction_industry_legacy_value_forces_reload(monkeypatch) -> None:
    class FakeResult:
        def all(self):
            return [("600519", "白酒")]

    class FakeSession:
        def execute(self, _statement):
            return FakeResult()

    auction._industry_cache = (datetime.now(), {"legacy": "value"})
    try:
        mapping = auction._industry_by_code(FakeSession())
        assert mapping == {"600519": "白酒"}
        valid, value = api_cache.unwrap_cache_value(
            auction._industry_cache[1],
            key=auction._INDUSTRY_CACHE_KEY,
            query_mode=api_cache.CURRENT_SNAPSHOT_ONLY,
        )
        assert valid is True and value == {"600519": "白酒"}
    finally:
        auction._industry_cache = None


def test_market_industry_cache_rejects_old_entry() -> None:
    market._INDUSTRY_CACHE = (
        TODAY,
        100,
        datetime.now(),
        {"legacy": True},
    )
    try:
        key = api_cache.display_cache_key(
            "market.industry_breadth",
            {"days": market.INDUSTRY_MA_LOOKBACK},
            dataset_fingerprint=f"{TODAY.isoformat()}|100",
        )
        valid, _ = api_cache.unwrap_cache_value(
            market._INDUSTRY_CACHE[3], key=key, query_mode=api_cache.CURRENT_SNAPSHOT_ONLY
        )
        assert valid is False
    finally:
        market._INDUSTRY_CACHE = None


def test_anomaly_caches_clear_both_namespaces() -> None:
    anomaly_map._START_CACHE["k"] = (datetime.now(), {})
    anomaly_map._MAP_CACHE["k"] = (datetime.now(), {})
    anomaly_map.invalidate_theme_cache()
    assert anomaly_map._START_CACHE == {}
    assert anomaly_map._MAP_CACHE == {}


def test_patterns_trend_key_isolated_by_day_and_fingerprint() -> None:
    class FakeBind:
        pass

    class FakeSession:
        def get_bind(self):
            return FakeBind()

    session = FakeSession()
    a = patterns._trend_cache_key(session, date(2026, 11, 16), date(2026, 11, 17), date(2026, 11, 17), 5000)
    b = patterns._trend_cache_key(session, date(2026, 11, 17), date(2026, 11, 17), date(2026, 11, 17), 5000)
    c = patterns._trend_cache_key(session, date(2026, 11, 16), date(2026, 11, 17), date(2026, 11, 17), 5001)
    assert len({a, b, c}) == 3
    assert a.startswith("m675-api-cache-1:")


def test_current_and_historical_keys_never_overlap() -> None:
    current = api_cache.display_cache_key("patterns.hits", {"date": None})
    historical = api_cache.display_cache_key(
        "patterns.hits", {"date": None}, query_mode="HISTORICAL_RAW_DISPLAY", as_of=TODAY
    )
    assert current != historical


def test_cache_value_schema_mismatch_is_miss() -> None:
    key = api_cache.display_cache_key("x", {})
    entry = api_cache.wrap_cache_value(key, 1, query_mode=api_cache.CURRENT_SNAPSHOT_ONLY)
    entry["schema_version"] = "m676-cache-value-0"
    assert api_cache.unwrap_cache_value(entry, key=key, query_mode=api_cache.CURRENT_SNAPSHOT_ONLY) == (
        False,
        None,
    )


def test_research_screen_cache_disabled_without_revision(monkeypatch) -> None:
    from app.services import research_screen

    class NotReady:
        ready = False
        state = "NOT_READY"
        reason = "synthetic test"

    monkeypatch.setattr(research_screen.data_revision, "status", lambda _session: NotReady())
    research_screen.clear_cache()
    value = research_screen._compute_verified(
        None, "probe", TODAY, (), lambda: {"v": 1}, NotReady()
    )
    assert value == {"v": 1}
    assert research_screen._CACHE == {}
    research_screen.clear_cache()


def test_cache_identity_does_not_accept_empty_timezone() -> None:
    from app.services.trend_engine.historical_api_cache import CacheIdentityError

    with pytest.raises(CacheIdentityError):
        api_cache.display_cache_key("x", {}, timezone_name="")
