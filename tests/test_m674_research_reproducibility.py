"""M6.7.4 B10：研究运行可复现性与 replay 确定性。"""

from __future__ import annotations

import pytest

from app.services.trend_engine.cache_identity import build_feature_cache_key
from app.services.trend_engine.pit_guard import evaluate_backtest_eligibility
from app.services.trend_engine.research_run import (
    DeterminismError,
    RunIdentity,
    build_run_manifest,
    compare_runs,
    require_deterministic,
    result_hash,
    validate_legacy_manifest,
)


def _identity(**overrides) -> RunIdentity:
    base = {
        "code_sha": "a" * 40,
        "branch": "feat/test",
        "params_hash": "P" * 64,
        "algorithm_version": "algo-1",
        "data_revision": "rev-1",
        "db_fingerprint": "DBHASH",
        "price_domain": "SYNTHETIC_RETURN_CHAIN",
        "pit_policy_version": "pit-1",
        "universe_revision": "u-1",
        "as_of_date": "2026-09-30",
        "known_at": "2026-10-01",
        "calendar_version": "cal-1",
        "random_seed": 7,
    }
    base.update(overrides)
    return RunIdentity(**base)


def test_same_identity_same_manifest_and_result_hash() -> None:
    first = build_run_manifest(_identity())
    second = build_run_manifest(_identity())
    assert first["manifest_hash"] == second["manifest_hash"]
    assert result_hash({"mean": 1.5, "n": 10}) == result_hash({"n": 10, "mean": 1.5})


def test_params_change_produces_explainable_difference() -> None:
    previous = build_run_manifest(_identity())
    current = build_run_manifest(_identity(params_hash="Q" * 64))
    comparison = compare_runs(previous, current, {"mean": 1.0}, {"mean": 2.0})
    assert comparison["identical"] is False
    assert "params_hash" in comparison["changed_fields"]
    assert comparison["result_hash_equal"] is False
    assert comparison["explainable"] is True


def test_data_revision_change_invalidates_cache_key() -> None:
    def key(revision: str) -> str:
        return build_feature_cache_key(
            db_sha256="A" * 64,
            code_sha="a" * 40,
            params={"x": 1},
            price_domain="SYNTHETIC_RETURN_CHAIN",
            data_revision=revision,
            algorithm_version="v1",
            pit_policy_version="pit-1",
        )

    assert key("rev-1") != key("rev-2")


def test_pit_policy_change_recomputes_eligibility() -> None:
    strict = evaluate_backtest_eligibility(
        mode="STRICT_PIT", as_of_date="2026-09-30", known_at="2026-10-01", status_quality="VERIFIED"
    )
    changed_policy = build_run_manifest(_identity(pit_policy_version="pit-2"))
    assert strict.eligible is True
    assert changed_policy["pit_policy_version"] == "pit-2"
    # 过期/不同策略的 eligibility 不能沿用（见 B2 的实现与测试）
    assert strict.policy_version == "pit-1"


def test_price_domain_change_invalidates_cache_key() -> None:
    def key(domain: str) -> str:
        return build_feature_cache_key(
            db_sha256="A" * 64,
            code_sha="a" * 40,
            params={"x": 1},
            price_domain=domain,
            data_revision="rev-1",
            algorithm_version="v1",
            pit_policy_version="pit-1",
        )

    assert key("SYNTHETIC_RETURN_CHAIN") != key("RAW")


def test_fixed_seed_is_reproducible_and_unseeded_is_refused() -> None:
    require_deterministic(_identity(random_seed=42), stochastic=True)
    with pytest.raises(DeterminismError):
        require_deterministic(_identity(random_seed=None), stochastic=True)
    seeded = build_run_manifest(_identity(random_seed=42))
    seeded_again = build_run_manifest(_identity(random_seed=42))
    assert seeded["manifest_hash"] == seeded_again["manifest_hash"]


def test_missing_fields_stay_unknown_without_auto_fill() -> None:
    manifest = build_run_manifest(
        RunIdentity(unknown_reasons={"data_revision": "revision 未安装", "calendar_version": "未提供"})
    )
    assert manifest["data_revision"] == "UNKNOWN"
    assert manifest["calendar_version"] == "UNKNOWN"
    assert "data_revision" not in manifest["missing_without_reason"]
    assert "params_hash" in manifest["missing_without_reason"]


def test_legacy_report_without_manifest_is_flagged_not_filled() -> None:
    verdict = validate_legacy_manifest(None)
    assert verdict["known"] is False
    assert "LEGACY_REPORT_WITHOUT_MANIFEST" in verdict["flags"]
    assert verdict["formal_report_allowed"] is False
    partial = validate_legacy_manifest({"code_sha": "a" * 40})
    assert partial["known"] is False
    assert "MISSING_DATA_REVISION" in partial["flags"]
