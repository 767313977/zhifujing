"""M6.7.1 B7：PIT 时间选择、冲突与质量传播测试。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.trend_engine import data_contracts as dc  # noqa: E402


def test_quality_propagates_worst_status() -> None:
    assert dc.propagate_quality_status(["VERIFIED", "PARTIAL"]) == "PARTIAL"
    assert dc.propagate_quality_status(["PARTIAL", "UNKNOWN"]) == "UNKNOWN"
    assert dc.propagate_quality_status(["UNKNOWN", "REJECTED"]) == "REJECTED"
    assert dc.propagate_quality_status([]) == "UNKNOWN"


def test_resolve_as_of_requires_known_at() -> None:
    verdict = dc.resolve_as_of_record([], as_of="2025-06-30", known_at=None)
    assert verdict["reason"] == "KNOWN_AT_REQUIRED"
    assert verdict["record"] is None


def test_resolve_picks_latest_available_before_known_at() -> None:
    records = [
        {"revision": 1, "effective_from": "2024-01-01", "available_at": "2024-01-02"},
        {"revision": 2, "effective_from": "2024-01-01", "available_at": "2025-01-02"},
        {"revision": 3, "effective_from": "2024-01-01", "available_at": "2025-07-02"},
    ]
    verdict = dc.resolve_as_of_record(records, as_of="2025-06-30", known_at="2025-06-30")
    assert verdict["record"]["revision"] == 2
    assert verdict["candidates"] == 2


def test_future_record_does_not_change_past_result() -> None:
    records = [{"effective_from": "2024-01-01", "available_at": "2024-01-02", "value": "old"}]
    before = dc.resolve_as_of_record(records, as_of="2024-06-30", known_at="2024-06-30")
    records.append({"effective_from": "2024-01-01", "available_at": "2026-01-01", "value": "new"})
    after = dc.resolve_as_of_record(records, as_of="2024-06-30", known_at="2024-06-30")
    assert before["record"]["value"] == after["record"]["value"] == "old"


def test_cancelled_records_ignored() -> None:
    records = [{"effective_from": "2024-01-01", "available_at": "2024-01-02", "is_cancelled": True}]
    assert dc.resolve_as_of_record(records, as_of="2024-06-30", known_at="2024-06-30")["reason"] == "NO_MATCHING_RECORD"


def test_detect_temporal_conflict_flags_overlap() -> None:
    events = [
        {"security_id": "600519.SH", "effective_from": "2024-01-01", "effective_to": "2024-06-01", "revision_id": "A"},
        {"security_id": "600519.SH", "effective_from": "2024-05-01", "effective_to": None, "revision_id": "B"},
    ]
    conflicts = dc.detect_temporal_conflict(events)
    assert len(conflicts) == 1
    assert conflicts[0]["security_id"] == "600519.SH"


def test_detect_temporal_conflict_clean_when_disjoint() -> None:
    events = [
        {"security_id": "600519.SH", "effective_from": "2024-01-01", "effective_to": "2024-06-01"},
        {"security_id": "600519.SH", "effective_from": "2024-06-01", "effective_to": None},
    ]
    assert dc.detect_temporal_conflict(events) == []
