"""M6.7.2 B6：历史 universe 生产接线测试。"""

from __future__ import annotations

from app.services.trend_engine.security_status import InMemoryStatusRepository, SecurityStatusEvent
from app.services.trend_engine.universe import (
    SecurityRef,
    build_historical_universe,
    is_backtest_eligible,
)
from app.services.trend_engine.pit_guard import evaluate_backtest_eligibility


def _event(security_id: str, status: str, start: str, available: str) -> SecurityStatusEvent:
    return SecurityStatusEvent(
        security_id=security_id,
        status=status,
        effective_from=start,
        available_at=available,
        source="fixture",
        source_record_id=f"{security_id}-{status}",
        quality_status="VERIFIED",
    )


def test_missing_repository_keeps_all_unknown() -> None:
    decision = build_historical_universe(
        securities=[SecurityRef("600000", "浦发银行"), SecurityRef("000001", "平安银行")],
        as_of_date="2026-11-13",
        known_at="2026-11-14",
        repository=None,
        universe_revision="u-1",
    )
    assert decision.included == []
    assert len(decision.unknown) == 2
    assert is_backtest_eligible(decision)["eligible"] is False


def test_excluded_members_are_preserved_with_reason() -> None:
    repository = InMemoryStatusRepository(
        [
            _event("600000", "NORMAL", "2020-01-01", "2020-01-02"),
            _event("000001", "DELISTED", "2025-01-01", "2025-01-02"),
        ]
    )
    decision = build_historical_universe(
        securities=[SecurityRef("600000"), SecurityRef("000001")],
        as_of_date="2026-11-13",
        known_at="2026-11-14",
        repository=repository,
        universe_revision="u-1",
    )
    assert decision.included == ["600000"]
    assert decision.excluded[0]["security_id"] == "000001"
    assert decision.excluded[0]["reason"] == "DELISTED"
    assert decision.quality_status == "VERIFIED"


def test_unknown_members_block_strict_backtest() -> None:
    repository = InMemoryStatusRepository([_event("600000", "NORMAL", "2020-01-01", "2020-01-02")])
    decision = build_historical_universe(
        securities=[SecurityRef("600000"), SecurityRef("000001")],
        as_of_date="2026-11-13",
        known_at="2026-11-14",
        repository=repository,
        universe_revision="u-1",
    )
    result = evaluate_backtest_eligibility(
        mode="STRICT_PIT",
        as_of_date="2026-11-13",
        known_at="2026-11-14",
        status_quality="VERIFIED",
        universe_decision=decision,
    )
    assert result.eligible is False
    assert "UNIVERSE_UNKNOWN_MEMBERS" in result.reasons


def test_missing_revision_is_explicit() -> None:
    decision = build_historical_universe(
        securities=[SecurityRef("600000")],
        as_of_date="2026-11-13",
        known_at="2026-11-14",
        repository=None,
        universe_revision="",
    )
    assert decision.quality_status == "PARTIAL"
    assert decision.excluded[0]["reason"] == "UNIVERSE_REVISION_MISSING"
