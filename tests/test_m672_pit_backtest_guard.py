"""M6.7.2 B5：PIT 回测准入守卫测试。"""

from __future__ import annotations

import pytest

from app.services.trend_engine.pit_guard import (
    ResearchMode,
    NotBacktestEligible,
    evaluate_backtest_eligibility,
    require_backtest_eligible,
)
from app.services.trend_engine.universe import UniverseDecision


def _universe(unknown: list[str] | None = None) -> UniverseDecision:
    decision = UniverseDecision(as_of_date="2026-11-13", known_at="2026-11-14", universe_revision="u-1")
    decision.included = ["600000"]
    decision.unknown = unknown or []
    decision.coverage = {
        "total": 1 + len(decision.unknown),
        "included": 1,
        "excluded": 0,
        "unknown": len(decision.unknown),
        "included_ratio": 1.0,
        "unknown_ratio": 0.0,
    }
    decision.quality_status = "UNKNOWN" if decision.unknown else "VERIFIED"
    return decision


def test_strict_requires_known_at() -> None:
    result = evaluate_backtest_eligibility(mode=ResearchMode.STRICT_PIT, as_of_date="2026-11-13")
    assert result.eligible is False
    assert result.status == "PIT_UNVERIFIED"
    assert "KNOWN_AT_REQUIRED" in result.reasons


def test_strict_blocks_without_status_source() -> None:
    result = evaluate_backtest_eligibility(
        mode="STRICT_PIT",
        as_of_date="2026-11-13",
        known_at="2026-11-14",
        universe_decision=_universe(),
    )
    assert result.eligible is False
    assert "STATUS_SOURCE_MISSING" in result.reasons


def test_strict_blocks_universe_unknown_members() -> None:
    result = evaluate_backtest_eligibility(
        mode="STRICT_PIT",
        as_of_date="2026-11-13",
        known_at="2026-11-14",
        status_quality="VERIFIED",
        universe_decision=_universe(["000001"]),
    )
    assert result.eligible is False
    assert result.status == "NOT_BACKTEST_ELIGIBLE"
    assert "UNIVERSE_UNKNOWN_MEMBERS" in result.reasons
    assert result.metrics["unknown"] == 1


def test_strict_passes_only_with_full_evidence() -> None:
    result = evaluate_backtest_eligibility(
        mode="STRICT_PIT",
        as_of_date="2026-11-13",
        known_at="2026-11-14",
        status_quality="VERIFIED",
        universe_decision=_universe(),
    )
    assert result.eligible is True
    assert result.formal_report_allowed is True
    require_backtest_eligible(result)


def test_current_snapshot_is_never_historical() -> None:
    result = evaluate_backtest_eligibility(mode="CURRENT_SNAPSHOT_ONLY")
    assert result.eligible is False
    assert result.status == "PIT_UNVERIFIED"
    with pytest.raises(NotBacktestEligible):
        require_backtest_eligible(result)


def test_exploratory_runs_but_is_not_formal() -> None:
    result = evaluate_backtest_eligibility(mode="NON_PIT_EXPLORATORY")
    assert result.eligible is True
    assert result.formal_report_allowed is False
    assert result.status == "NON_PIT_EXPLORATORY"


def test_unknown_mode_is_blocked() -> None:
    result = evaluate_backtest_eligibility(mode="WHATEVER")
    assert result.eligible is False
    assert result.reasons == ["UNKNOWN_RESEARCH_MODE"]
