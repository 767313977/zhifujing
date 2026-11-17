"""M6.7.6 B3：Scheduler lease 过期恢复与 stale RUNNING 处理。"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from app.services.trend_engine import job_store as js

T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")


def _ctx(**overrides) -> js.st.JobContext:
    base = {
        "job_type": "daily_tail",
        "target_date": date(2026, 11, 17),
        "data_revision": "rev-9",
        "calendar_version": "cal-9",
        "observed_at": T0,
    }
    base.update(overrides)
    return js.st.JobContext(**base)


def _store(tmp_path: Path) -> js.SqliteJobStore:
    return js.open_job_store(tmp_path / "jobs.db", create=True)


def _running_job(store: js.SqliteJobStore, *, lease_seconds: int = 10, max_attempts: int = 3) -> str:
    job_id = store.enqueue(
        _ctx(), payload_hash="PAYLOAD-R", max_attempts=max_attempts, now=T0
    ).job_id
    store.claim(job_id, worker_id="worker-a", lease_seconds=lease_seconds, now=T0)
    return job_id


def test_stale_running_is_requeued_for_retry(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=10)
    recovered = store.recover_stale_running(now=T0 + timedelta(minutes=5))
    assert [record.job_id for record in recovered] == [job_id]
    record = store.get(job_id)
    assert record.state == js.STATE_RETRY_WAIT
    assert record.last_error_code == "WORKER_LEASE_EXPIRED"
    assert record.attempt_number == 1
    assert record.lease_owner is None
    # 恢复后可重新调度并 claim
    store.promote_due_retries(now=T0 + timedelta(minutes=6))
    retry = store.claim(job_id, worker_id="worker-b", now=T0 + timedelta(minutes=6))
    assert retry.attempt_number == 2


def test_stale_running_with_exhausted_attempts_fails_final(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=10, max_attempts=1)
    store.recover_stale_running(now=T0 + timedelta(minutes=5))
    record = store.get(job_id)
    assert record.state == js.STATE_FAILED_FINAL
    assert record.finished_at is not None
    assert record.last_error_code == "WORKER_LEASE_EXPIRED"
    assert store.counts_by_state() == {"FAILED_FINAL": 1}


def test_lease_not_expired_is_not_recovered(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=600)
    assert store.recover_stale_running(now=T0 + timedelta(minutes=1)) == []
    assert store.get(job_id).state == js.STATE_RUNNING


def test_heartbeat_prevents_recovery(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=10)
    store.heartbeat(job_id, worker_id="worker-a", lease_seconds=600, now=T0 + timedelta(minutes=1))
    assert store.recover_stale_running(now=T0 + timedelta(minutes=5)) == []
    assert store.get(job_id).state == js.STATE_RUNNING


def test_recovery_preserves_original_context_and_revision(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=10)
    before = store.get(job_id)
    store.recover_stale_running(now=T0 + timedelta(minutes=5))
    after = store.get(job_id)
    assert after.original_context_json == before.original_context_json
    assert after.data_revision == "rev-9"
    assert after.calendar_version == "cal-9"
    assert after.idempotency_key == before.idempotency_key
    assert after.target_trading_date == "2026-11-17"


def test_recovery_leaves_audit_trail(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=10)
    store.recover_stale_running(now=T0 + timedelta(minutes=5))
    rows = store.transitions(job_id)
    last = rows[-1]
    assert last["from_state"] == js.STATE_RUNNING
    assert last["to_state"] == js.STATE_RETRY_WAIT
    assert last["actor"] == "recovery"
    assert last["reason"] == "WORKER_LEASE_EXPIRED"


def test_recovery_is_idempotent_on_second_scan(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=10)
    store.recover_stale_running(now=T0 + timedelta(minutes=5))
    assert store.recover_stale_running(now=T0 + timedelta(minutes=6)) == []
    assert store.get(job_id).state == js.STATE_RETRY_WAIT


def test_concurrent_recovery_scan_single_effect(tmp_path: Path) -> None:
    import threading

    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=10)
    results: list[int] = []
    lock = threading.Lock()

    def scan() -> None:
        found = store.recover_stale_running(now=T0 + timedelta(minutes=5))
        with lock:
            results.append(len(found))

    threads = [threading.Thread(target=scan) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [0, 1]
    assert store.get(job_id).state == js.STATE_RETRY_WAIT


def test_cancel_retry_wait_is_terminal(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=10)
    store.recover_stale_running(now=T0 + timedelta(minutes=5))
    result = store.cancel(job_id, now=T0 + timedelta(minutes=6))
    assert result.cancelled is True
    assert store.get(job_id).state == js.STATE_CANCELLED
    assert store.recover_stale_running(now=T0 + timedelta(minutes=7)) == []


def test_worker_crash_then_new_worker_succeeds(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=10)
    store.recover_stale_running(now=T0 + timedelta(minutes=5))
    store.promote_due_retries(now=T0 + timedelta(minutes=5))
    store.claim(job_id, worker_id="worker-b", now=T0 + timedelta(minutes=5))
    record = store.succeed(
        job_id, worker_id="worker-b", result_artifact_id="artifact-9", now=T0 + timedelta(minutes=6)
    )
    assert record.state == js.STATE_SUCCEEDED
    assert record.attempt_number == 2
    assert record.result_artifact_id == "artifact-9"
    assert [row["state"] for row in store.attempts(job_id)] == [
        js.STATE_RETRY_WAIT,
        js.STATE_SUCCEEDED,
    ]


def test_lease_grace_is_respected(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _running_job(store, lease_seconds=10)
    # 到期后 5 分钟，但要求 10 分钟宽限 → 不恢复
    assert store.recover_stale_running(lease_grace_seconds=600, now=T0 + timedelta(minutes=5)) == []
    assert store.get(job_id).state == js.STATE_RUNNING
    pytest_assert_after = store.recover_stale_running(
        lease_grace_seconds=60, now=T0 + timedelta(minutes=5)
    )
    assert [record.job_id for record in pytest_assert_after] == [job_id]
