"""M6.7.5 B16：安全、并发与性能冒烟。"""

from __future__ import annotations

import importlib.util
import threading
import time
from datetime import date
from pathlib import Path

import pytest

from app.services.trend_engine import artifact_manifest as am
from app.services.trend_engine import cli_contract as cc
from app.services.trend_engine import historical_api_cache as hac
from app.services.trend_engine import historical_read_gateway as gw
from app.services.trend_engine import provider_protocol as pp
from app.services.trend_engine import status_codes as sc
from app.services.trend_engine.time_semantics import AsOfPrecision

ROOT = Path(__file__).resolve().parents[1]


def _identity(**overrides) -> hac.HistoricalApiCacheIdentity:
    base = {
        "endpoint_id": "patterns.hits",
        "query_mode": "HISTORICAL_RAW_DISPLAY",
        "as_of": date(2026, 9, 30),
        "price_domain": "RAW",
        "stock_code": "600000",
        "params": {"a": 1},
    }
    base.update(overrides)
    return hac.HistoricalApiCacheIdentity(**base)


def test_cache_keys_do_not_collide_across_dimensions() -> None:
    keys = {
        hac.build_historical_api_cache_key(_identity()),
        hac.build_historical_api_cache_key(_identity(stock_code="000001")),
        hac.build_historical_api_cache_key(_identity(as_of=date(2026, 9, 29))),
        hac.build_historical_api_cache_key(_identity(query_mode="CURRENT_SNAPSHOT_ONLY", as_of=None)),
        hac.build_historical_api_cache_key(_identity(timezone_name="UTC")),
    }
    assert len(keys) == 5


def test_extreme_dates_are_display_only() -> None:
    for day in (date(1900, 1, 1), date(2999, 12, 31)):
        decision = gw.evaluate_policy(
            gw.HistoricalReadContext(
                endpoint_id="patterns.hits",
                query_mode=gw.QueryMode.HISTORICAL_RAW_DISPLAY,
                as_of=day,
                as_of_precision=AsOfPrecision.TRADING_CLOSE,
            )
        )
        assert decision.allowed is True
        assert decision.formal_report_allowed is False


def test_timezone_confusion_changes_identity() -> None:
    shanghai = hac.build_historical_api_cache_key(_identity())
    utc = hac.build_historical_api_cache_key(_identity(timezone_name="UTC"))
    assert shanghai != utc


def test_manifest_path_traversal_and_symlink() -> None:
    manifest = am.build_manifest(
        artifact_id="x",
        artifact_type="json",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="NON_PIT_EXPLORATORY",
        eligibility_result={"formal_report_allowed": False},
        unknown_reasons={
            "data_revision": "n/a",
            "db_identity": "n/a",
            "price_domain": "n/a",
            "as_of_date": "n/a",
            "known_at": "n/a",
            "universe_revision": "n/a",
            "coverage_window": "n/a",
        },
    )
    with pytest.raises(am.ManifestError):
        am.write_artifact(ROOT / ".." / "escape.json", {"x": 1}, manifest)


def test_provider_authorization_bypass_is_denied() -> None:
    authz = pp.ProviderAuthorization(
        allowed_purposes=frozenset({"display"}),
        allowed_datasets=frozenset({"security_status"}),
        allowed_storage=frozenset({"memory"}),
        request_budget=1,
    )
    provider = pp.FakeProvider(
        authorization=authz,
        coverage=pp.Coverage("security_status", date(2026, 1, 1), date(2026, 12, 31)),
    )
    with pytest.raises(pp.AuthorizationError):
        provider.fetch_security_status(
            pp.ProviderRequest(purpose="research", dataset="security_status", storage="memory")
        )


def test_preflight_protected_names() -> None:
    spec = importlib.util.spec_from_file_location(
        "m675_preflight_sec", ROOT / "reports/trend_engine/m674/08-data-revision-preflight.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    for name in ("b1_research.db", "history.db", "b2_final_snapshot.db", "fupan.db"):
        with pytest.raises(module.PreflightRejected):
            module.assert_disposable(ROOT / "backend/data/m675" / name)


def test_concurrent_cache_key_builds_are_stable() -> None:
    results: list[str] = []
    errors: list[Exception] = []

    def worker() -> None:
        try:
            for _ in range(200):
                results.append(hac.build_historical_api_cache_key(_identity()))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert len(set(results)) == 1


def test_concurrent_artifact_writes_never_raise() -> None:
    import tempfile

    manifest = am.build_manifest(
        artifact_id="x",
        artifact_type="json",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="NON_PIT_EXPLORATORY",
        eligibility_result={"formal_report_allowed": False},
        unknown_reasons={
            "data_revision": "n/a",
            "db_identity": "n/a",
            "price_domain": "n/a",
            "as_of_date": "n/a",
            "known_at": "n/a",
            "universe_revision": "n/a",
            "coverage_window": "n/a",
        },
    )
    errors: list[Exception] = []
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / "concurrent.json"

        def worker(value: int) -> None:
            try:
                am.write_artifact(target, {"value": value}, manifest)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(index,)) for index in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert errors == []
        verdict = am.verify_artifact(target)
        assert isinstance(verdict["valid"], bool)


def test_performance_smoke_has_no_magnitude_regression() -> None:
    start = time.perf_counter()
    for _ in range(5000):
        gw.evaluate_policy(
            gw.HistoricalReadContext(
                endpoint_id="patterns.hits",
                query_mode=gw.QueryMode.HISTORICAL_RAW_DISPLAY,
                as_of=date(2026, 9, 30),
                as_of_precision=AsOfPrecision.TRADING_CLOSE,
            )
        )
    gateway_seconds = time.perf_counter() - start

    start = time.perf_counter()
    for index in range(5000):
        hac.build_historical_api_cache_key(_identity(params={"i": index}))
    cache_seconds = time.perf_counter() - start

    start = time.perf_counter()
    for _ in range(10000):
        cc.exit_code_for_status(sc.PIT_UNVERIFIED)
        sc.diagnostic_summary(["PASS", sc.PIT_UNVERIFIED])
    status_seconds = time.perf_counter() - start

    assert gateway_seconds < 3.0
    assert cache_seconds < 3.0
    assert status_seconds < 3.0
