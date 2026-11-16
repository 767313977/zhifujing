"""M6.7.5 B6：历史 API 缓存身份与失效。"""

from __future__ import annotations

from datetime import date

import pytest

from app.services.trend_engine.historical_api_cache import (
    NO_REVISION,
    SCHEMA_VERSION,
    CacheIdentityError,
    HistoricalApiCacheIdentity,
    build_historical_api_cache_key,
    validate_cached_entry,
)


def _identity(**overrides) -> HistoricalApiCacheIdentity:
    base = {
        "endpoint_id": "patterns.hits",
        "query_mode": "HISTORICAL_RAW_DISPLAY",
        "as_of": date(2026, 9, 30),
        "known_at": None,
        "data_revision": None,
        "price_domain": "RAW",
        "stock_code": "600000",
        "params": {"min_score": 60.0, "pattern": ["a", "b"]},
    }
    base.update(overrides)
    return HistoricalApiCacheIdentity(**base)


def test_same_code_different_as_of_does_not_share() -> None:
    first = build_historical_api_cache_key(_identity())
    second = build_historical_api_cache_key(_identity(as_of=date(2026, 9, 29)))
    assert first != second


def test_same_date_different_known_at_does_not_share() -> None:
    first = build_historical_api_cache_key(_identity(known_at="2026-09-30T16:00:00+08:00"))
    second = build_historical_api_cache_key(_identity(known_at="2026-10-01T08:00:00+08:00"))
    assert first != second


def test_modes_never_share() -> None:
    raw = build_historical_api_cache_key(_identity())
    current = build_historical_api_cache_key(_identity(query_mode="CURRENT_SNAPSHOT_ONLY", as_of=None))
    exploratory = build_historical_api_cache_key(_identity(query_mode="EXPLORATORY_HISTORICAL"))
    assert len({raw, current, exploratory}) == 3


def test_revision_and_policy_changes_invalidate() -> None:
    base = _identity(query_mode="HISTORICAL_PIT_DISPLAY", data_revision="rev-1", known_at="2026-09-30T16:00:00+08:00", price_domain="VERIFIED_QFQ", pit_policy_version="pit-1")
    assert build_historical_api_cache_key(base) != build_historical_api_cache_key(
        _identity(query_mode="HISTORICAL_PIT_DISPLAY", data_revision="rev-2", known_at="2026-09-30T16:00:00+08:00", price_domain="VERIFIED_QFQ", pit_policy_version="pit-1")
    )
    assert build_historical_api_cache_key(base) != build_historical_api_cache_key(
        _identity(query_mode="HISTORICAL_PIT_DISPLAY", data_revision="rev-1", known_at="2026-09-30T16:00:00+08:00", price_domain="VERIFIED_QFQ", pit_policy_version="pit-2")
    )


def test_pit_requires_full_evidence() -> None:
    with pytest.raises(CacheIdentityError):
        build_historical_api_cache_key(_identity(query_mode="HISTORICAL_PIT_DISPLAY"))
    with pytest.raises(CacheIdentityError):
        build_historical_api_cache_key(
            _identity(query_mode="HISTORICAL_PIT_DISPLAY", data_revision="rev-1", known_at="2026-09-30T16:00:00+08:00", price_domain="UNKNOWN", pit_policy_version="pit-1")
        )


def test_raw_display_marks_no_revision() -> None:
    key = build_historical_api_cache_key(_identity())
    assert key.startswith(SCHEMA_VERSION + ":")
    # 相同输入的 raw 键稳定
    assert key == build_historical_api_cache_key(_identity())


def test_unknown_revision_cannot_enter_pit_cache() -> None:
    with pytest.raises(CacheIdentityError):
        build_historical_api_cache_key(
            _identity(query_mode="HISTORICAL_PIT_DISPLAY", data_revision=NO_REVISION, known_at="2026-09-30T16:00:00+08:00", price_domain="VERIFIED_QFQ", pit_policy_version="pit-1")
        )


def test_params_order_is_irrelevant() -> None:
    first = build_historical_api_cache_key(_identity(params={"a": 1, "b": 2}))
    second = build_historical_api_cache_key(_identity(params={"b": 2, "a": 1}))
    assert first == second


def test_timezone_change_changes_key() -> None:
    assert build_historical_api_cache_key(_identity()) != build_historical_api_cache_key(
        _identity(timezone_name="UTC")
    )


def test_schema_version_mismatch_fails_closed() -> None:
    with pytest.raises(CacheIdentityError):
        build_historical_api_cache_key(_identity(schema_version="m674-old"))
    identity = _identity()
    entry = {
        "schema_version": "m674-old",
        "key": build_historical_api_cache_key(identity),
        "query_mode": identity.query_mode,
        "data_revision": "rev-1",
    }
    verdict = validate_cached_entry(entry, identity)
    assert verdict["valid"] is False
    assert "SCHEMA_VERSION_MISMATCH" in verdict["flags"]


def test_corrupted_or_mismatched_entry_is_miss() -> None:
    identity = _identity()
    assert validate_cached_entry(None, identity)["flags"] == ["CACHE_MISS"]
    entry = {
        "schema_version": identity.schema_version,
        "key": "wrong",
        "query_mode": identity.query_mode,
        "data_revision": "rev-1",
    }
    verdict = validate_cached_entry(entry, identity)
    assert "CACHE_KEY_MISMATCH" in verdict["flags"]


def test_historical_mode_without_as_of_is_rejected() -> None:
    with pytest.raises(CacheIdentityError):
        build_historical_api_cache_key(_identity(as_of=None))
