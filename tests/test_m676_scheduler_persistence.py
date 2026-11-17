"""M6.7.6 B3：Scheduler durable job context store（持久化与幂等）。"""

from __future__ import annotations

import shutil
import sqlite3
import threading
from datetime import datetime, date, timedelta
from pathlib import Path

import pytest

from app.services.trend_engine import job_store as js

T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")


def _ctx(**overrides) -> js.st.JobContext:
    base = {
        "job_type": "collect_daily",
        "target_date": date(2026, 11, 17),
        "data_revision": "rev-1",
        "calendar_version": "cal-1",
        "observed_at": T0,
        "params": {"source": "synthetic"},
    }
    base.update(overrides)
    return js.st.JobContext(**base)


def _store(tmp_path: Path, name: str = "jobs.db", **kwargs) -> js.SqliteJobStore:
    return js.open_job_store(tmp_path / name, create=True, **kwargs)


def _enqueue(store: js.SqliteJobStore, **kwargs) -> js.EnqueueResult:
    return store.enqueue(_ctx(), payload_hash="PAYLOAD-A", now=T0, **kwargs)


# ---------------------------------------------------------------- 幂等


def test_enqueue_is_idempotent_for_same_key_and_payload(tmp_path: Path) -> None:
    store = _store(tmp_path)
    first = _enqueue(store)
    second = _enqueue(store)
    assert first.created is True
    assert second.created is False
    assert second.job_id == first.job_id
    assert store.counts_by_state() == {"SCHEDULED": 1}


def test_same_key_different_payload_is_rejected_without_overwrite(tmp_path: Path) -> None:
    store = _store(tmp_path)
    first = _enqueue(store)
    with pytest.raises(js.IdempotencyConflict):
        store.enqueue(_ctx(), payload_hash="PAYLOAD-B", now=T0)
    record = store.get(first.job_id)
    assert record.payload_hash == "PAYLOAD-A"
    assert store.counts_by_state() == {"SCHEDULED": 1}


def test_enqueue_requires_payload_hash_and_positive_attempts(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(js.JobStoreError):
        store.enqueue(_ctx(), payload_hash="", now=T0)
    with pytest.raises(js.JobStoreError):
        store.enqueue(_ctx(), payload_hash="P", max_attempts=0, now=T0)


def test_different_business_identity_creates_second_job(tmp_path: Path) -> None:
    store = _store(tmp_path)
    a = _enqueue(store)
    b = store.enqueue(_ctx(data_revision="rev-2"), payload_hash="PAYLOAD-A", now=T0)
    assert a.job_id != b.job_id
    assert store.counts_by_state() == {"SCHEDULED": 2}


# ---------------------------------------------------------------- claim


def test_two_workers_claim_only_one_wins(tmp_path: Path) -> None:
    store = _store(tmp_path, busy_timeout_ms=5000)
    job_id = _enqueue(store).job_id
    barrier = threading.Barrier(2)
    results: list[str] = []
    lock = threading.Lock()

    def worker(name: str) -> None:
        barrier.wait()
        try:
            record = store.claim(job_id, worker_id=name, now=T0)
            with lock:
                results.append(f"ok:{record.lease_owner}:{record.attempt_number}")
        except js.ClaimLost:
            with lock:
                results.append(f"lost:{name}")

    threads = [threading.Thread(target=worker, args=(f"w{i}",)) for i in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(results) == 2
    assert sum(1 for item in results if item.startswith("ok:")) == 1
    record = store.get(job_id)
    assert record.state == js.STATE_RUNNING
    assert record.attempt_number == 1
    assert len(store.attempts(job_id)) == 1


def test_claim_after_terminal_is_rejected(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    store.claim(job_id, worker_id="w1", now=T0)
    store.succeed(job_id, worker_id="w1", now=T0)
    with pytest.raises(js.IllegalTransition):
        store.claim(job_id, worker_id="w2", now=T0)


def test_claim_missing_job_raises_not_found(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(js.JobNotFound):
        store.claim("job-missing", worker_id="w1", now=T0)


def test_heartbeat_requires_current_lease(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    store.claim(job_id, worker_id="w1", now=T0)
    with pytest.raises(js.ClaimLost):
        store.heartbeat(job_id, worker_id="w2", now=T0)


# ---------------------------------------------------------------- 重试


def test_retry_preserves_original_context_fields(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    store.claim(job_id, worker_id="w1", now=T0)
    before = store.get(job_id)
    failed = store.fail(
        job_id,
        worker_id="w1",
        retryable=True,
        error_class="RETRYABLE_TRANSIENT",
        error_code="TIMEOUT",
        retry_delay_seconds=0,
        now=T0 + timedelta(minutes=1),
    )
    assert failed.state == js.STATE_RETRY_WAIT
    assert failed.original_context_json == before.original_context_json
    assert failed.data_revision == "rev-1"
    assert failed.calendar_version == "cal-1"
    assert failed.target_trading_date == "2026-11-17"
    assert failed.attempt_number == 1

    store.promote_due_retries(now=T0 + timedelta(minutes=2))
    retry = store.claim(job_id, worker_id="w2", now=T0 + timedelta(minutes=2))
    assert retry.attempt_number == 2
    assert retry.data_revision == "rev-1"
    assert retry.calendar_version == "cal-1"


def test_retry_exhaustion_goes_failed_final(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store, max_attempts=2).job_id
    for attempt in (1, 2):
        store.claim(job_id, worker_id=f"w{attempt}", now=T0)
        record = store.fail(
            job_id,
            worker_id=f"w{attempt}",
            retryable=True,
            error_class="RETRYABLE_TRANSIENT",
            error_code="TIMEOUT",
            retry_delay_seconds=0,
            now=T0,
        )
        if attempt == 1:
            assert record.state == js.STATE_RETRY_WAIT
            store.promote_due_retries(now=T0)
    assert record.state == js.STATE_FAILED_FINAL
    assert record.finished_at is not None
    assert record.last_error_code == "TIMEOUT"
    with pytest.raises(js.IllegalTransition):
        store.claim(job_id, worker_id="w3", now=T0)


def test_non_retryable_failure_is_terminal_immediately(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    store.claim(job_id, worker_id="w1", now=T0)
    record = store.fail(
        job_id,
        worker_id="w1",
        retryable=False,
        error_class="DATA_INTEGRITY_FAILURE",
        error_code="DATA_QUALITY_INVALID",
        now=T0,
    )
    assert record.state == js.STATE_FAILED_FINAL
    assert record.state not in js.ACTIVE_STATES


def test_retry_cannot_be_claimed_before_retry_after(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    store.claim(job_id, worker_id="w1", now=T0)
    store.fail(
        job_id,
        worker_id="w1",
        retryable=True,
        error_class="RETRYABLE_TRANSIENT",
        error_code="TIMEOUT",
        retry_delay_seconds=600,
        now=T0,
    )
    with pytest.raises(js.IllegalTransition):
        store.claim(job_id, worker_id="w2", now=T0)
    assert store.promote_due_retries(now=T0 + timedelta(seconds=60)) == 0


# ---------------------------------------------------------------- 终态


def test_terminal_state_cannot_be_overwritten(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    store.claim(job_id, worker_id="w1", now=T0)
    store.succeed(job_id, worker_id="w1", now=T0)
    with pytest.raises(js.IllegalTransition):
        store.succeed(job_id, worker_id="w1", now=T0)
    with pytest.raises(js.IllegalTransition):
        store.fail(
            job_id,
            worker_id="w1",
            retryable=True,
            error_class="RETRYABLE_TRANSIENT",
            error_code="TIMEOUT",
            now=T0,
        )


def test_failure_never_marked_success_and_artifact_link(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    store.claim(job_id, worker_id="w1", now=T0)
    record = store.succeed(job_id, worker_id="w1", result_artifact_id="artifact-001", now=T0)
    assert record.state == js.STATE_SUCCEEDED
    assert record.result_artifact_id == "artifact-001"
    assert store.attempts(job_id)[0]["state"] == js.STATE_SUCCEEDED


# ---------------------------------------------------------------- 取消


def test_cancel_scheduled_is_immediate(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    result = store.cancel(job_id, now=T0)
    assert result.cancelled is True
    assert store.get(job_id).state == js.STATE_CANCELLED
    again = store.cancel(job_id, now=T0)
    assert again.cancelled is False


def test_cancel_running_only_requests(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    store.claim(job_id, worker_id="w1", now=T0)
    result = store.cancel(job_id, now=T0)
    assert result.cancelled is False
    assert result.cancel_requested is True
    record = store.get(job_id)
    assert record.state == js.STATE_RUNNING
    assert record.cancel_requested_at is not None
    # 执行方在检查点确认前，成功仍然可以落地；随后取消不能再覆盖终态
    store.succeed(job_id, worker_id="w1", now=T0)
    assert store.cancel(job_id, now=T0).state == js.STATE_SUCCEEDED


# ---------------------------------------------------------------- 时间语义


def test_requested_as_of_is_not_filled_with_now(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    assert store.get(job_id).requested_as_of is None
    claimed = store.claim(job_id, worker_id="w1", now=T0)
    assert store.attempts(job_id)[0]["observed_at"] is None
    assert claimed.requested_as_of is None


def test_requested_as_of_is_persisted_when_supplied(tmp_path: Path) -> None:
    store = _store(tmp_path)
    as_of = datetime.fromisoformat("2026-11-17T15:00:00+08:00")
    job_id = _enqueue(store, requested_as_of=as_of).job_id
    record = store.get(job_id)
    assert record.requested_as_of == "2026-11-17T07:00:00.000000+00:00"
    store.claim(job_id, worker_id="w1", now=T0)
    assert store.attempts(job_id)[0]["observed_at"] == record.requested_as_of


def test_naive_timestamps_are_rejected(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(js.JobStoreError):
        store.enqueue(_ctx(), payload_hash="P", now=datetime(2026, 1, 1, 15, 0))


# ---------------------------------------------------------------- 失败关闭


def test_missing_store_requires_explicit_create(tmp_path: Path) -> None:
    with pytest.raises(js.SchemaMismatch):
        js.open_job_store(tmp_path / "absent.db")


def test_non_sqlite_file_fails_closed(tmp_path: Path) -> None:
    path = tmp_path / "broken.db"
    path.write_bytes(b"not a sqlite database at all")
    with pytest.raises(js.StoreCorrupted):
        js.open_job_store(path, create=True)


def test_schema_version_mismatch_fails_closed(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store_path = store.path
    with sqlite3.connect(str(store_path)) as conn:
        conn.execute("UPDATE job_schema_meta SET value='2' WHERE key='schema_version'")
        conn.commit()
    with pytest.raises(js.SchemaMismatch):
        js.open_job_store(store_path, create=True)


def test_db_locked_raises_store_busy(tmp_path: Path) -> None:
    store = _store(tmp_path, busy_timeout_ms=50)
    blocker = sqlite3.connect(str(store.path), isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(js.StoreBusy):
            store.enqueue(_ctx(), payload_hash="PAYLOAD-A", now=T0)
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()


def test_unknown_state_row_is_rejected() -> None:
    class FakeRow:
        def keys(self):
            return [
                "job_id",
                "idempotency_key",
                "payload_hash",
                "job_type",
                "target_trading_date",
                "requested_as_of",
                "original_context_json",
                "data_revision",
                "calendar_version",
                "query_mode",
                "state",
                "attempt_number",
                "max_attempts",
                "retry_after",
                "created_at",
                "scheduled_at",
                "started_at",
                "finished_at",
                "last_error_class",
                "last_error_code",
                "diagnostic_id",
                "result_artifact_id",
                "lease_owner",
                "lease_expires_at",
                "heartbeat_at",
                "cancel_requested_at",
                "schema_version",
            ]

        def __getitem__(self, key):
            values = {name: None for name in self.keys()}
            values.update({"job_id": "job-x", "state": "WEIRD_STATE"})
            return values[key]

    with pytest.raises(js.UnknownState):
        js.SqliteJobStore._record(FakeRow())


def test_backup_restore_preserves_state(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    store.claim(job_id, worker_id="w1", now=T0)
    backup = tmp_path / "restored.db"
    shutil.copy2(store.path, backup)
    restored = js.open_job_store(backup)
    record = restored.get(job_id)
    assert record.state == js.STATE_RUNNING
    assert record.attempt_number == 1
    assert len(restored.attempts(job_id)) == 1
    assert restored.counts_by_state() == {"RUNNING": 1}


def test_transition_audit_is_append_only_sequence(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = _enqueue(store).job_id
    store.claim(job_id, worker_id="w1", now=T0)
    store.succeed(job_id, worker_id="w1", now=T0)
    rows = store.transitions(job_id)
    assert [row["from_state"] for row in rows] == ["CREATED", "SCHEDULED", "RUNNING"]
    assert [row["to_state"] for row in rows] == ["SCHEDULED", "RUNNING", "SUCCEEDED"]
    assert rows == sorted(rows, key=lambda row: row["id"])
