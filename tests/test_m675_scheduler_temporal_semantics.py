"""M6.7.5 B10：Scheduler / Job 时间语义与重试。"""

from __future__ import annotations

from datetime import date, datetime, time

from app.services.trend_engine import scheduler_temporal as st


def _ctx(**overrides) -> st.JobContext:
    base = {
        "job_type": "collect_daily",
        "target_date": date(2026, 9, 30),
        "data_revision": "rev-1",
        "calendar_version": "cal-1",
        "observed_at": datetime.fromisoformat("2026-09-30T15:10:00+08:00"),
        "known_at": datetime.fromisoformat("2026-09-30T15:05:00+08:00"),
        "params": {"source": "ifind"},
    }
    base.update(overrides)
    return st.JobContext(**base)


def test_idempotency_key_stability_and_sensitivity() -> None:
    base = st.build_idempotency_key(_ctx())
    assert base == st.build_idempotency_key(_ctx())
    assert base != st.build_idempotency_key(_ctx(target_date=date(2026, 10, 1)))
    assert base != st.build_idempotency_key(_ctx(data_revision="rev-2"))
    assert base != st.build_idempotency_key(_ctx(calendar_version="cal-2"))
    assert base != st.build_idempotency_key(_ctx(params={"source": "other"}))
    assert base.startswith("job:")


def test_retry_preserves_original_context() -> None:
    original = _ctx()
    retry = st.build_retry_context(original, attempt=2, observed_at=datetime.fromisoformat("2026-09-30T15:30:00+08:00"))
    assert retry.data_revision == original.data_revision
    assert retry.calendar_version == original.calendar_version
    assert retry.target_date == original.target_date
    assert retry.known_at == original.known_at
    assert retry.attempt == 2
    assert st.build_idempotency_key(retry) == st.build_idempotency_key(original)


def test_retry_attempt_must_increase_by_one() -> None:
    import pytest

    with pytest.raises(st.JobContextError):
        st.build_retry_context(_ctx(), attempt=3)
    with pytest.raises(st.JobContextError):
        st.build_retry_context(_ctx(), attempt=0)


def test_current_job_requires_observed_at_and_calendar() -> None:
    flags = st.validate_job_context(_ctx(observed_at=None, calendar_version=None))["flags"]
    assert "OBSERVED_AT_MISSING" in flags
    assert "CALENDAR_VERSION_MISSING" in flags


def test_backfill_without_pit_is_marked() -> None:
    verdict = st.validate_job_context(_ctx(backfill=True, pit_verified=False))
    assert "PIT_UNVERIFIED" in verdict["flags"]
    assert verdict["pit_verified"] is False
    ok = st.validate_job_context(_ctx(backfill=True, pit_verified=True))
    assert ok["pit_verified"] is True


def test_failure_is_never_success() -> None:
    assert st.completion_status(st.JOB_STATUS_SUCCESS)["exit_code"] == 0
    partial = st.completion_status(st.JOB_STATUS_PARTIAL)
    assert partial["success"] is False and partial["exit_code"] == 3
    failed = st.completion_status(st.JOB_STATUS_FAILED)
    assert failed["success"] is False and failed["exit_code"] == 6


def test_dst_ambiguity_is_explicit() -> None:
    # 2026-11-01 01:30 America/New_York 出现两次
    issue = st.detect_dst_issue(date(2026, 11, 1), time(1, 30), "America/New_York")
    assert issue["ambiguous"] is True
    assert "DST_AMBIGUOUS" in issue["flags"]

    # 2026-03-08 02:30 不存在
    missing = st.detect_dst_issue(date(2026, 3, 8), time(2, 30), "America/New_York")
    assert missing["nonexistent"] is True
    assert "DST_NONEXISTENT" in missing["flags"]

    normal = st.detect_dst_issue(date(2026, 9, 30), time(15, 10), "Asia/Shanghai")
    assert normal["flags"] == []
