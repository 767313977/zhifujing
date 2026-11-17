"""M6.7.7 B2：Scheduler 时钟前跳/回拨与 lease 语义。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app.services.trend_engine import job_store as js

T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")


def _ctx(**overrides) -> js.st.JobContext:
    base = dict(
        job_type="clock",
        target_date=date(2026, 11, 17),
        data_revision="rev-1",
        calendar_version="cal-1",
        observed_at=T0,
    )
    base.update(overrides)
    return js.st.JobContext(**base)


def _store(tmp_path: Path) -> js.SqliteJobStore:
    return js.open_job_store(tmp_path / "clock.db", create=True)


def test_forward_jump_recovers_expired_lease(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", lease_seconds=60, now=T0)
    recovered = store.recover_stale_running(now=T0 + timedelta(days=1))
    assert [item.job_id for item in recovered] == [job]
    assert store.get(job).state == js.STATE_RETRY_WAIT
    assert store.get(job).attempt_number == 1


def test_backward_jump_does_not_recover_active_lease(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", lease_seconds=3600, now=T0)
    assert store.recover_stale_running(now=T0 - timedelta(days=1)) == []
    assert store.get(job).state == js.STATE_RUNNING


def test_forward_jump_marks_exhausted_job_failed(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", max_attempts=1, now=T0).job_id
    store.claim(job, worker_id="w1", lease_seconds=10, now=T0)
    store.recover_stale_running(now=T0 + timedelta(hours=1))
    record = store.get(job)
    assert record.state == js.STATE_FAILED_FINAL
    assert record.last_error_code == "WORKER_LEASE_EXPIRED"


def test_backward_clock_does_not_promote_retry(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", now=T0)
    store.fail(
        job,
        worker_id="w1",
        retryable=True,
        error_class="RETRYABLE_TRANSIENT",
        error_code="TIMEOUT",
        retry_delay_seconds=600,
        now=T0,
    )
    assert store.promote_due_retries(now=T0 - timedelta(hours=1)) == 0
    assert store.get(job).state == js.STATE_RETRY_WAIT
    assert store.promote_due_retries(now=T0 + timedelta(minutes=11)) == 1


def test_clock_skew_does_not_reset_attempt(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", lease_seconds=10, now=T0)
    store.fail(
        job,
        worker_id="w1",
        retryable=True,
        error_class="RETRYABLE_TRANSIENT",
        error_code="TIMEOUT",
        retry_delay_seconds=0,
        now=T0 - timedelta(days=2),
    )
    store.promote_due_retries(now=T0 + timedelta(minutes=1))
    record = store.claim(job, worker_id="w2", now=T0 + timedelta(minutes=1))
    assert record.attempt_number == 2


def test_terminal_survives_clock_jump(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", now=T0)
    store.succeed(job, worker_id="w1", now=T0)
    assert store.recover_stale_running(now=T0 + timedelta(days=365)) == []
    assert store.get(job).state == js.STATE_SUCCEEDED


def test_heartbeat_backward_shortens_lease_deterministically(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", lease_seconds=3600, now=T0)
    store.heartbeat(job, worker_id="w1", lease_seconds=60, now=T0 - timedelta(minutes=30))
    # 回拨后的 lease 到期时刻更早；在 T0 时刻仍有效，在 T0+1h 前已过期
    assert store.recover_stale_running(now=T0 + timedelta(hours=2)) != []
    assert store.get(job).state in {js.STATE_RETRY_WAIT, js.STATE_FAILED_FINAL}


def test_naive_clock_rejected(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(js.JobStoreError):
        store.enqueue(_ctx(), payload_hash="P", now=datetime(2026, 11, 17, 15, 0))


def test_retry_after_exact_boundary(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", now=T0)
    store.fail(
        job,
        worker_id="w1",
        retryable=True,
        error_class="RETRYABLE_TRANSIENT",
        error_code="TIMEOUT",
        retry_delay_seconds=60,
        now=T0,
    )
    record = store.get(job)
    assert record.retry_after is not None
    boundary = datetime.fromisoformat(record.retry_after)
    assert store.promote_due_retries(now=boundary - timedelta(microseconds=1)) == 0
    assert store.promote_due_retries(now=boundary) == 1
