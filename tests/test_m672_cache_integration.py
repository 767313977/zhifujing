"""M6.7.2 B4：缓存身份接线测试。"""

from __future__ import annotations

from datetime import date

import pytest

from app.services import data_revision
from app.services.trend_engine import cache_identity as ci


class _State:
    def __init__(self, ready: bool = True) -> None:
        self.ready = ready
        self.identity = ("db", ("path", 1, 2), "uuid-1")
        self.version = (("stock_daily", 3), ("rps", 2))
        self.reason = ""


def test_synthetic_key_parts_contains_identity_dimensions() -> None:
    parts = ci.synthetic_key_parts("consumer", "algo-v1")
    assert parts == ("consumer", "SYNTHETIC_RETURN_CHAIN", "algo-v1", "pit-1")
    with pytest.raises(ci.CacheIdentityError):
        ci.synthetic_key_parts("", "algo-v1")


def test_research_cache_key_carries_price_domain() -> None:
    from app.services import research_screen

    key = research_screen._cache_key("screen", date(2026, 11, 13), ("p",), _State())
    assert "SYNTHETIC_RETURN_CHAIN" in key
    assert "research-screen-1" in key
    assert "pit-1" in key


def test_pool_cache_key_carries_price_domain(monkeypatch) -> None:
    from app.api import pools

    monkeypatch.setattr(data_revision, "status", lambda session: _State())
    key = pools._effective_key(("raw", 1), session=object())
    assert key is not None
    assert "SYNTHETIC_RETURN_CHAIN" in key
    assert "pool-track-1" in key


def test_pool_cache_key_fails_closed_without_revision(monkeypatch) -> None:
    from app.api import pools

    monkeypatch.setattr(data_revision, "status", lambda session: _State(ready=False))
    monkeypatch.setattr(data_revision, "log_unavailable", lambda state: None)
    assert pools._effective_key(("raw", 1), session=object()) is None


def test_resolve_db_identity_requires_ready_revision(monkeypatch) -> None:
    monkeypatch.setattr(data_revision, "status", lambda session: _State(ready=False))
    with pytest.raises(ci.CacheIdentityUnavailable):
        ci.resolve_db_identity(object())


def test_guarded_feature_key_is_deterministic_and_domain_separated(monkeypatch) -> None:
    monkeypatch.setattr(data_revision, "status", lambda session: _State())
    left = ci.build_guarded_feature_key(
        object(),
        params={"window": 20},
        price_domain="SYNTHETIC_RETURN_CHAIN",
        algorithm_version="algo-v1",
    )
    right = ci.build_guarded_feature_key(
        object(),
        params={"window": 20},
        price_domain="SYNTHETIC_RETURN_CHAIN",
        algorithm_version="algo-v1",
    )
    other = ci.build_guarded_feature_key(
        object(),
        params={"window": 20},
        price_domain="RAW",
        algorithm_version="algo-v1",
    )
    assert left == right
    assert left != other
    assert left.startswith("m671:")


def test_guarded_feature_key_rejects_unknown_domain(monkeypatch) -> None:
    monkeypatch.setattr(data_revision, "status", lambda session: _State())
    with pytest.raises(ci.CacheIdentityError):
        ci.build_guarded_feature_key(
            object(),
            params={"window": 20},
            price_domain="UNKNOWN",
            algorithm_version="algo-v1",
        )
