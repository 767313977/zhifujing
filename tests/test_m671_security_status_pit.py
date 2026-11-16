"""M6.7.1 B5：历史证券状态 PIT 测试。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.trend_engine import security_status as ss  # noqa: E402


def _repo(*events: ss.SecurityStatusEvent) -> ss.InMemoryStatusRepository:
    return ss.InMemoryStatusRepository(list(events))


def test_strict_pit_requires_known_at() -> None:
    snapshot = ss.get_security_status(repository=_repo(), security_id="600519.SH", as_of_date="2025-06-30")
    assert snapshot.reason == "KNOWN_AT_REQUIRED"
    assert snapshot.status == "UNKNOWN"
    assert snapshot.quality_status == "PIT_UNVERIFIED"


def test_missing_repository_is_unknown_not_normal() -> None:
    snapshot = ss.get_security_status(
        repository=None, security_id="600519.SH", as_of_date="2025-06-30", known_at="2025-07-01"
    )
    assert snapshot.status == "UNKNOWN"
    assert snapshot.reason == "NO_STATUS_SOURCE"


def test_event_visible_only_after_available_at() -> None:
    repo = _repo(
        ss.SecurityStatusEvent(
            security_id="000001.SZ",
            status="ST",
            effective_from="2025-04-30",
            announced_at="2025-04-28",
            available_at="2025-04-29",
            source_record_id="E1",
        )
    )
    before = ss.get_security_status(
        repository=repo, security_id="000001.SZ", as_of_date="2025-06-30", known_at="2025-04-28"
    )
    after = ss.get_security_status(
        repository=repo, security_id="000001.SZ", as_of_date="2025-06-30", known_at="2025-04-30"
    )
    assert before.status == "UNKNOWN"
    assert before.reason == "NO_MATCHING_EVENT"
    assert after.status == "ST"
    assert after.quality_status == "VERIFIED"


def test_effective_window_boundaries() -> None:
    repo = _repo(
        ss.SecurityStatusEvent(
            security_id="000002.SZ",
            status="ST",
            effective_from="2025-04-30",
            effective_to="2025-11-01",
            available_at="2025-04-29",
            source_record_id="E2",
        )
    )
    inside = ss.get_security_status(
        repository=repo, security_id="000002.SZ", as_of_date="2025-10-31", known_at="2025-11-02"
    )
    outside = ss.get_security_status(
        repository=repo, security_id="000002.SZ", as_of_date="2025-11-01", known_at="2025-11-02"
    )
    assert inside.status == "ST"
    assert outside.status == "UNKNOWN"


def test_conflicting_statuses_not_resolved_silently() -> None:
    repo = _repo(
        ss.SecurityStatusEvent(
            security_id="300750.SZ", status="ST", effective_from="2025-01-01", available_at="2025-01-01", source_record_id="A"
        ),
        ss.SecurityStatusEvent(
            security_id="300750.SZ",
            status="NORMAL",
            effective_from="2025-01-01",
            available_at="2025-01-01",
            source_record_id="B",
        ),
    )
    snapshot = ss.get_security_status(
        repository=repo, security_id="300750.SZ", as_of_date="2025-06-30", known_at="2025-06-30"
    )
    assert snapshot.reason == "CONFLICT"
    assert snapshot.quality_status == "CONFLICT"


def test_cancelled_event_ignored() -> None:
    repo = _repo(
        ss.SecurityStatusEvent(
            security_id="600000.SH",
            status="ST",
            effective_from="2025-01-01",
            available_at="2025-01-01",
            is_cancelled=True,
        )
    )
    snapshot = ss.get_security_status(
        repository=repo, security_id="600000.SH", as_of_date="2025-06-30", known_at="2025-06-30"
    )
    assert snapshot.status == "UNKNOWN"


def test_current_name_heuristic_is_not_historical() -> None:
    result = ss.current_name_heuristic("*ST 示例")
    assert result["status"] == "STAR_ST"
    assert result["basis"] == "CURRENT_SNAPSHOT_HEURISTIC"
    assert result["historical_usable"] is False


def test_worse_status_ordering() -> None:
    assert ss.worse_status("ST", "DELISTED") == "DELISTED"
    assert ss.worse_status("NORMAL", "ST") == "ST"
    assert ss.worse_status("UNKNOWN", "NORMAL") == "NORMAL"
