"""M6.7.1 B6：历史证券池 unknown/excluded 语义测试。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.trend_engine import security_status as ss  # noqa: E402
from app.services.trend_engine import universe as uni  # noqa: E402


def _repo() -> ss.InMemoryStatusRepository:
    return ss.InMemoryStatusRepository(
        [
            ss.SecurityStatusEvent(
                security_id="600519.SH", status="NORMAL", effective_from="2001-01-01", available_at="2001-01-01"
            ),
            ss.SecurityStatusEvent(
                security_id="000001.SZ", status="DELISTED", effective_from="2025-05-01", available_at="2025-04-30"
            ),
            ss.SecurityStatusEvent(
                security_id="000002.SZ", status="SUSPENDED", effective_from="2025-06-01", available_at="2025-06-01"
            ),
        ]
    )


def _securities() -> list[uni.SecurityRef]:
    return [
        uni.SecurityRef("600519.SH"),
        uni.SecurityRef("000001.SZ"),
        uni.SecurityRef("000002.SZ"),
        uni.SecurityRef("300999.SZ"),
    ]


def test_universe_separates_included_excluded_unknown() -> None:
    decision = uni.build_historical_universe(
        securities=_securities(),
        as_of_date="2025-06-30",
        known_at="2025-07-01",
        repository=_repo(),
        universe_revision="u1",
    )
    assert decision.included == ["600519.SH"]
    assert {item["security_id"] for item in decision.excluded} == {"000001.SZ", "000002.SZ"}
    assert decision.unknown == ["300999.SZ"]
    assert decision.quality_status == "PARTIAL"


def test_unknown_not_silently_dropped() -> None:
    decision = uni.build_historical_universe(
        securities=[uni.SecurityRef("300999.SZ")],
        as_of_date="2025-06-30",
        known_at="2025-07-01",
        repository=_repo(),
        universe_revision="u1",
    )
    assert decision.included == []
    assert decision.unknown == ["300999.SZ"]
    verdict = uni.is_backtest_eligible(decision)
    assert verdict["eligible"] is False
    assert verdict["reason"] == "UNKNOWN_MEMBERS_PRESENT"


def test_missing_revision_is_flagged() -> None:
    decision = uni.build_historical_universe(
        securities=_securities(),
        as_of_date="2025-06-30",
        known_at="2025-07-01",
        repository=_repo(),
        universe_revision="",
    )
    assert decision.quality_status == "PARTIAL"
    assert decision.excluded[0]["reason"] == "UNIVERSE_REVISION_MISSING"


def test_strict_pit_without_known_at_marks_all_unknown() -> None:
    decision = uni.build_historical_universe(
        securities=_securities(),
        as_of_date="2025-06-30",
        known_at=None,
        repository=_repo(),
        universe_revision="u1",
    )
    assert decision.included == []
    assert len(decision.unknown) == 4


def test_coverage_ratios() -> None:
    decision = uni.build_historical_universe(
        securities=_securities(),
        as_of_date="2025-06-30",
        known_at="2025-07-01",
        repository=_repo(),
        universe_revision="u1",
    )
    assert decision.coverage["total"] == 4
    assert decision.coverage["included"] == 1
    assert decision.coverage["unknown"] == 1
