"""M6.7.6 B7：体检缓存与 API 缓存统一策略。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.api import stock as stock_api
from app.services.trend_engine import cache_policy as cp
from app.services.trend_engine.cache_identity import CacheIdentityUnavailable

ROOT = Path(__file__).resolve().parents[1]
PROTECTED_DBS = (
    ROOT / "backend/data/b1_research.db",
    ROOT / "backend/data/history.db",
    ROOT / "backend/data/b2_final_snapshot.db",
    ROOT / "backend/data/fupan.db",
)


def test_request_memo_is_always_allowed() -> None:
    for mode in ("CURRENT_SNAPSHOT_ONLY", "HISTORICAL_PIT_DISPLAY", "WEIRD"):
        decision = cp.evaluate_cache_policy(query_mode=mode, requested_scope=cp.REQUEST_MEMO)
        assert decision.allowed is True
        assert decision.scope == cp.REQUEST_MEMO


def test_cross_process_cache_is_rejected() -> None:
    decision = cp.evaluate_cache_policy(
        query_mode="CURRENT_SNAPSHOT_ONLY",
        requested_scope=cp.SHARED_CROSS_PROCESS,
        data_revision="rev-1",
    )
    assert decision.allowed is False
    assert decision.reason == "NO_CROSS_PROCESS_BACKEND"


def test_unknown_mode_and_scope_fail_closed() -> None:
    assert cp.evaluate_cache_policy(query_mode="WEIRD").allowed is False
    assert cp.evaluate_cache_policy(query_mode="CURRENT_SNAPSHOT_ONLY", requested_scope="weird").allowed is False


def test_current_snapshot_requires_revision_or_fingerprint() -> None:
    denied = cp.evaluate_cache_policy(query_mode="CURRENT_SNAPSHOT_ONLY")
    assert denied.allowed is False
    assert denied.reason == "REVISION_UNKNOWN_NO_FINGERPRINT"
    assert cp.evaluate_cache_policy(query_mode="CURRENT_SNAPSHOT_ONLY", data_revision="rev-1").allowed is True
    assert cp.evaluate_cache_policy(query_mode="CURRENT_SNAPSHOT_ONLY", dataset_fingerprint="2026-11-17").allowed is True
    for bogus in ("UNKNOWN", "NO_REVISION", "DATA_REVISION_UNKNOWN", ""):
        assert cp.trusted_revision(bogus) is False


def test_raw_history_allows_fingerprint_but_pit_requires_full_identity() -> None:
    raw = cp.evaluate_cache_policy(
        query_mode="HISTORICAL_RAW_DISPLAY", dataset_fingerprint="2026-11-17|2026-11-17"
    )
    assert raw.allowed is True
    assert cp.evaluate_cache_policy(query_mode="HISTORICAL_RAW_DISPLAY").allowed is False

    pit_missing = cp.evaluate_cache_policy(query_mode="HISTORICAL_PIT_DISPLAY")
    assert pit_missing.allowed is False
    assert pit_missing.requires_revision is True
    assert (
        cp.evaluate_cache_policy(
            query_mode="HISTORICAL_PIT_DISPLAY",
            data_revision="rev-1",
            known_at="2026-11-17T15:00:00+08:00",
            price_domain="RAW",
            pit_policy_version="pit-1",
        ).allowed
        is True
    )


def test_pit_rejects_untrusted_price_domain_and_missing_policy() -> None:
    base = dict(
        query_mode="HISTORICAL_PIT_DISPLAY",
        data_revision="rev-1",
        known_at="2026-11-17T15:00:00+08:00",
        pit_policy_version="pit-1",
    )
    assert cp.evaluate_cache_policy(**base, price_domain="UNKNOWN").reason == "PIT_PRICE_DOMAIN_UNTRUSTED"
    assert cp.evaluate_cache_policy(**base, price_domain="SYNTHETIC_RETURN_CHAIN").allowed is False
    no_policy = dict(base)
    no_policy.pop("pit_policy_version")
    assert cp.evaluate_cache_policy(**no_policy, price_domain="RAW").reason == "PIT_POLICY_MISSING"


# ---------------------------------------------------------------- 体检缓存


def test_trap_key_disabled_without_revision(monkeypatch) -> None:
    def unavailable(_session):
        raise CacheIdentityUnavailable("DATA_REVISION_UNKNOWN")

    monkeypatch.setattr(stock_api, "resolve_db_identity", unavailable)
    assert stock_api._trap_key("600519", object()) is None


def test_trap_key_namespace_changes_with_revision(monkeypatch) -> None:
    monkeypatch.setattr(stock_api, "resolve_db_identity", lambda _session: "IDENTITY-A")
    first = stock_api._trap_key("600519", object())
    monkeypatch.setattr(stock_api, "resolve_db_identity", lambda _session: "IDENTITY-B")
    second = stock_api._trap_key("600519", object())
    assert first is not None and second is not None
    assert first != second
    assert first.endswith("IDENTITY-A")


def test_trap_key_revision_disappearing_disables_shared_cache(monkeypatch) -> None:
    monkeypatch.setattr(stock_api, "resolve_db_identity", lambda _session: "IDENTITY-A")
    assert stock_api._trap_key("600519", object()) is not None

    def unavailable(_session):
        raise CacheIdentityUnavailable("DATA_REVISION_UNKNOWN")

    monkeypatch.setattr(stock_api, "resolve_db_identity", unavailable)
    assert stock_api._trap_key("600519", object()) is None


def test_trap_key_without_session_is_request_local() -> None:
    key = stock_api._trap_key("600519")
    assert key is not None
    assert "IDENTITY" not in key


def test_trap_key_rejects_untrusted_identity(monkeypatch) -> None:
    """identity 返回空串 / UNKNOWN 时不得构造共享键。"""
    for bogus in ("", "UNKNOWN", "NO_REVISION"):
        monkeypatch.setattr(stock_api, "resolve_db_identity", lambda _session, value=bogus: value)
        assert stock_api._trap_key("600519", object()) is None


def test_trap_key_ignores_policy_change_but_not_identity(monkeypatch) -> None:
    """策略层拒绝（revision 不可信）时返回 None，而不是沿用旧键。"""
    monkeypatch.setattr(stock_api, "resolve_db_identity", lambda _session: "NO_REVISION")
    assert stock_api._trap_key("600519", object()) is None


def test_health_cache_value_corruption_fails_closed() -> None:
    key = "code|SYNTHETIC_RETURN_CHAIN|trap-1|pit-1"
    stock_api._trap_cache[key] = (stock_api.datetime.now(), object())
    try:
        assert stock_api._trap_cache_get(key) is None
        assert key not in stock_api._trap_cache
    finally:
        stock_api._trap_cache.pop(key, None)


def test_four_protected_dbs_have_no_data_revision_table() -> None:
    checked = 0
    for path in PROTECTED_DBS:
        if not path.exists():
            continue
        uri = f"file:{path.as_posix()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        try:
            tables = {
                row[0]
                for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
        finally:
            connection.close()
        assert "data_revision" not in tables, f"{path.name} 不应安装 data_revision"
        checked += 1
    assert checked >= 1, "四个原始库都不存在，无法验证"


def test_shared_cache_deterministic_across_workers() -> None:
    """两个独立 worker 对同一输入必须得到同一决定（策略是纯函数）。"""
    kwargs = dict(query_mode="CURRENT_SNAPSHOT_ONLY", data_revision="rev-1")
    first = cp.evaluate_cache_policy(**kwargs).as_dict()
    second = cp.evaluate_cache_policy(**kwargs).as_dict()
    assert first == second
    assert first["allowed"] is True


@pytest.mark.parametrize("mode", ["CURRENT_SNAPSHOT_ONLY", "HISTORICAL_RAW_DISPLAY"])
def test_no_unknown_revision_shared_cache(mode: str) -> None:
    assert cp.evaluate_cache_policy(query_mode=mode, data_revision=None).allowed is False
