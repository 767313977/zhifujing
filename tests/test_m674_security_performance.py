"""M6.7.4 B12：安全、性能与关键回归。"""

from __future__ import annotations

import os
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

from app.services import patterns
from app.services.trend_engine import artifact_manifest as am
from app.services.trend_engine import provider_protocol as pp
from app.services.trend_engine.cache_identity import build_feature_cache_key
from app.services.trend_engine.pit_guard import ResearchMode, evaluate_backtest_eligibility
from app.services.trend_engine.pricing import PriceDomain, PriceSeriesMetadata

ROOT = Path(__file__).resolve().parents[1]
NEW_MODULES = (
    ROOT / "backend/app/services/trend_engine/artifact_manifest.py",
    ROOT / "backend/app/services/trend_engine/adjustment_evidence.py",
    ROOT / "backend/app/services/trend_engine/provider_protocol.py",
    ROOT / "backend/app/services/trend_engine/research_run.py",
)


def _preflight():
    import importlib.util

    path = ROOT / "reports/trend_engine/m674/08-data-revision-preflight.py"
    spec = importlib.util.spec_from_file_location("m674_preflight_security", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_preflight_rejects_protected_paths_even_with_env_override(monkeypatch, tmp_path: Path) -> None:
    module = _preflight()
    monkeypatch.setenv("M674_DISPOSABLE_DB", "1")
    for name in ("b1_research.db", "history.db", "b2_final_snapshot.db", "fupan.db"):
        with pytest.raises(module.PreflightRejected):
            module.assert_disposable(tmp_path / "m674" / name)
    with pytest.raises(module.PreflightRejected):
        module.assert_disposable(tmp_path / "m674" / "m64_staging" / "batch" / "x.db")


def test_new_modules_do_not_contain_secret_literals() -> None:
    for path in NEW_MODULES:
        source = path.read_text(encoding="utf-8")
        for token in ("Bearer ", "api_key=", "PRIVATE KEY", "webhook"):
            assert token not in source, f"{path.name} 含敏感字面量 {token}"


def test_fake_provider_never_network_and_budget_is_enforced() -> None:
    authz = pp.ProviderAuthorization(
        allowed_purposes=frozenset({"research_seed"}),
        allowed_datasets=frozenset({"security_status"}),
        allowed_storage=frozenset({"memory"}),
        request_budget=0,
    )
    provider = pp.FakeProvider(
        authorization=authz,
        coverage=pp.Coverage("security_status", date(2026, 1, 1), date(2026, 12, 31)),
    )
    assert provider.capabilities()["network"] is False
    with pytest.raises(pp.BudgetExceeded):
        provider.fetch_security_status(
            pp.ProviderRequest(
                purpose="research_seed",
                dataset="security_status",
                storage="memory",
                security_id="600000",
                as_of_date=date(2026, 3, 1),
            )
        )


def test_schema_mismatch_fails_closed() -> None:
    manifest = am.build_manifest(
        artifact_id="x",
        artifact_type="backtest_json",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="NON_PIT_EXPLORATORY",
        eligibility_result={"formal_report_allowed": False},
    )
    verdict = am.validate_manifest(manifest)
    assert verdict["valid"] is False
    with pytest.raises(am.ManifestError):
        am.write_artifact(Path(os.devnull), {"x": 1}, manifest)


def test_price_domain_unknown_is_rejected_for_research() -> None:
    from app.services.trend_engine.pricing import PriceDomainPolicy, require_price_domain, PriceDomainViolation

    policy = PriceDomainPolicy(consumer="test", required=PriceDomain.RAW, accepted=frozenset({PriceDomain.RAW}))
    with pytest.raises(PriceDomainViolation):
        require_price_domain(PriceSeriesMetadata(), policy)


def test_volume_mask_regression() -> None:
    rows = [
        {
            "date": date(2026, 1, 5) + timedelta(days=index),
            "open": 10.0,
            "high": 10.5,
            "low": 9.5,
            "close": 10.2,
            "volume": None if index == 3 else 1000.0,
            "amount": 10200.0,
            "pct_chg": 1.0,
        }
        for index in range(10)
    ]
    bars = patterns.build_return_chain_bars(rows, "600000")
    assert patterns.has_missing_volume(bars) is True
    assert np.isnan(patterns.volume_series(bars)[3])
    assert patterns.volume_at(bars, 3).value is None


def test_guard_regression_strict_cannot_pass_without_evidence() -> None:
    result = evaluate_backtest_eligibility(mode=ResearchMode.STRICT_PIT)
    assert result.eligible is False
    assert result.formal_report_allowed is False


def test_performance_smoke() -> None:
    """只做数量级保护；没有 M6.7.3 可信基线 → 报告中标记 BASELINE_UNAVAILABLE。"""
    start = time.perf_counter()
    for _ in range(5000):
        evaluate_backtest_eligibility(
            mode="STRICT_PIT", as_of_date="2026-09-30", known_at="2026-10-01", status_quality="VERIFIED"
        )
    guard_seconds = time.perf_counter() - start

    start = time.perf_counter()
    for _ in range(500):
        am.build_manifest(
            artifact_id="x",
            artifact_type="json",
            research_mode="NON_PIT_EXPLORATORY",
            formal_report_allowed=False,
            quality_status="NON_PIT_EXPLORATORY",
            eligibility_result={"formal_report_allowed": False},
            unknown_reasons={"data_revision": "n/a"},
        )
    manifest_seconds = time.perf_counter() - start

    start = time.perf_counter()
    for index in range(1000):
        build_feature_cache_key(
            db_sha256="A" * 64,
            code_sha="a" * 40,
            params={"i": index},
            price_domain="SYNTHETIC_RETURN_CHAIN",
            data_revision="r1",
            algorithm_version="v1",
            pit_policy_version="pit-1",
        )
    cache_seconds = time.perf_counter() - start

    bars = patterns.build_return_chain_bars(
        [
            {
                "date": date(2026, 1, 5) + timedelta(days=index),
                "open": 10.0,
                "high": 10.5,
                "low": 9.5,
                "close": 10.2,
                "volume": 1000.0,
                "amount": 10200.0,
                "pct_chg": 1.0,
            }
            for index in range(300)
        ],
        "600000",
    )
    start = time.perf_counter()
    for _ in range(2000):
        patterns.volume_series(bars)
        patterns.amount_series(bars)
    accessor_seconds = time.perf_counter() - start

    # 宽松上限：只防「数量级退化」，不当作性能基准
    assert guard_seconds < 3.0
    assert manifest_seconds < 5.0
    assert cache_seconds < 5.0
    assert accessor_seconds < 2.0
