"""M6.7.3 B8：质量状态定义与传播。"""

from __future__ import annotations

from datetime import date

from app.services.trend_engine import status_codes as sc
from app.services.trend_engine.coverage import DatasetCoverage, check_coverage
from app.services.trend_engine.pit_guard import evaluate_backtest_eligibility


def test_registry_covers_required_statuses() -> None:
    required = [
        sc.PRICE_DOMAIN_UNKNOWN,
        sc.PRICE_DOMAIN_UNAVAILABLE,
        sc.PIT_UNVERIFIED,
        sc.NOT_BACKTEST_ELIGIBLE,
        sc.OUTSIDE_COVERAGE,
        sc.NO_COVERAGE_DATA,
        sc.CACHE_IDENTITY_INCOMPLETE,
        sc.DATA_REVISION_UNKNOWN,
        sc.VOLUME_MISSING,
        sc.AMOUNT_MISSING,
        sc.DATA_QUALITY_INVALID,
    ]
    for status in required:
        entry = sc.describe_status(status)
        assert entry["known"] is True
        assert entry["next_action"]


def test_unknown_status_is_not_success() -> None:
    entry = sc.describe_status("SOMETHING_NEW")
    assert entry["known"] is False
    assert entry["formal_report_allowed"] is False


def test_pit_statuses_block_formal_report() -> None:
    strict = evaluate_backtest_eligibility(mode="STRICT_PIT")
    assert strict.status == "PIT_UNVERIFIED"
    assert sc.formal_report_allowed(strict.status) is False

    exploratory = evaluate_backtest_eligibility(mode="NON_PIT_EXPLORATORY")
    assert exploratory.status == "NON_PIT_EXPLORATORY"
    assert sc.formal_report_allowed(exploratory.status) is False


def test_coverage_statuses_are_registered() -> None:
    coverage = DatasetCoverage("stock_concept", None, date(2025, 3, 5), date(2026, 9, 28), 384)
    outside = check_coverage(date(2025, 1, 1), coverage)["status"]
    inside = check_coverage(date(2026, 1, 5), coverage)["status"]
    empty = check_coverage(date(2026, 1, 5), DatasetCoverage("stock_concept", None, None, None, 0))["status"]
    assert sc.formal_report_allowed(outside) is False
    assert sc.formal_report_allowed(inside) is True
    assert sc.formal_report_allowed(empty) is False


def test_worst_status_propagates() -> None:
    assert sc.propagate_statuses(["IN_COVERAGE", sc.PIT_UNVERIFIED]) == sc.PIT_UNVERIFIED
    assert sc.propagate_statuses(["PASS", "IN_COVERAGE"]) == "PASS"
    assert sc.propagate_statuses([]) == "UNKNOWN"


def test_volume_and_amount_missing_are_retryable_but_not_formal() -> None:
    for status in (sc.VOLUME_MISSING, sc.AMOUNT_MISSING):
        entry = sc.describe_status(status)
        assert entry["retryable"] is True
        assert entry["formal_report_allowed"] is False
        assert entry["cacheable"] is True
