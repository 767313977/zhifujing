"""M6.7.1 B8：特征缓存身份隔离测试。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.trend_engine import cache_identity as ci  # noqa: E402

BASE = dict(
    db_sha256="A" * 64,
    code_sha="abc123",
    params={"window": 20},
    price_domain="RAW",
    data_revision="rev1",
    algorithm_version="alg1",
    pit_policy_version="pit1",
)


def test_key_is_deterministic() -> None:
    assert ci.build_feature_cache_key(**BASE) == ci.build_feature_cache_key(**BASE)


@pytest.mark.parametrize(
    "field,value",
    [
        ("price_domain", "VERIFIED_QFQ"),
        ("price_domain", "SYNTHETIC_RETURN_CHAIN"),
        ("data_revision", "rev2"),
        ("algorithm_version", "alg2"),
        ("pit_policy_version", "pit2"),
    ],
)
def test_identity_changes_key(field: str, value: str) -> None:
    changed = dict(BASE)
    changed[field] = value
    assert ci.build_feature_cache_key(**changed) != ci.build_feature_cache_key(**BASE)


def test_raw_qfq_hfq_never_share_key() -> None:
    keys = {
        ci.build_feature_cache_key(**{**BASE, "price_domain": domain})
        for domain in ("RAW", "VERIFIED_QFQ", "VERIFIED_HFQ")
    }
    assert len(keys) == 3


def test_unknown_domain_not_cached() -> None:
    with pytest.raises(ci.CacheIdentityError):
        ci.build_feature_cache_key(**{**BASE, "price_domain": "UNKNOWN"})


def test_missing_required_identity_fails_closed() -> None:
    for field in ("data_revision", "algorithm_version", "pit_policy_version"):
        with pytest.raises(ci.CacheIdentityError):
            ci.build_feature_cache_key(**{**BASE, field: ""})


def test_unregistered_optional_field_rejected() -> None:
    with pytest.raises(ci.CacheIdentityError):
        ci.build_feature_cache_key(**BASE, surprise="x")


def test_optional_identity_changes_key() -> None:
    left = ci.build_feature_cache_key(**BASE, factor_version="f1")
    right = ci.build_feature_cache_key(**BASE, factor_version="f2")
    assert left != right


def test_legacy_key_still_available() -> None:
    legacy = ci.build_cache_key(db_sha256="A" * 64, code_sha="abc", params={"w": 1}, data_version="v1")
    assert legacy.startswith("m63:")
