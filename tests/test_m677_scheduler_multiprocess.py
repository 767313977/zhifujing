"""M6.7.7 B2：Scheduler 真多进程原子性（disposable SQLite）。"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app.services.trend_engine import job_store as js

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
WORKER = ROOT / "scripts/m677_job_worker.py"
T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")


def _ctx(**overrides) -> js.st.JobContext:
    base = dict(
        job_type="m677-bench",
        target_date=date(2026, 11, 17),
        data_revision="rev-1",
        calendar_version="cal-1",
        observed_at=T0,
    )
    base.update(overrides)
    return js.st.JobContext(**base)


def _store(tmp_path: Path, name: str = "mp.db", **kwargs) -> js.SqliteJobStore:
    return js.open_job_store(tmp_path / name, create=True, busy_timeout_ms=10000, **kwargs)


def _cmd(db: Path, mode: str, **kwargs) -> list[str]:
    command = [PYTHON, str(WORKER), "--db", str(db), "--mode", mode]
    for key, value in kwargs.items():
        command.extend([f"--{key.replace('_', '-')}", str(value)])
    return command


def _run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    env = dict(**__import__("os").environ)
    env["PYTHONPATH"] = str(ROOT / "backend")
    return subprocess.run(
        cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=timeout
    )


def _payload(process: subprocess.CompletedProcess) -> dict:
    lines = [line for line in process.stdout.splitlines() if line.strip()]
    assert lines, f"worker 无输出：stderr={process.stderr}"
    return json.loads(lines[-1])


def _run_parallel(commands: list[list[str]]) -> list[subprocess.CompletedProcess]:
    env = dict(**__import__("os").environ)
    env["PYTHONPATH"] = str(ROOT / "backend")
    processes = [
        subprocess.Popen(
            cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        for cmd in commands
    ]
    results = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=180)
        results.append(
            subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr)
        )
    return results


# ---------------------------------------------------------------- same key


def test_multiprocess_same_key_enqueue_single_job(tmp_path: Path) -> None:
    store = _store(tmp_path)
    commands = [
        _cmd(store.path, "same-key-enqueue", worker=f"w{i}", count=20) for i in range(4)
    ]
    results = _run_parallel(commands)
    payloads = [_payload(result) for result in results]
    assert all(result.returncode == 0 for result in results)
    job_ids = {job_id for payload in payloads for job_id in payload["job_ids"]}
    assert len(job_ids) == 1
    assert sum(payload["created"] for payload in payloads) == 1
    assert store.counts_by_state() == {"SCHEDULED": 1}
    assert store.get(next(iter(job_ids))) is not None


# ---------------------------------------------------------------- claim


def test_multiprocess_claim_single_winner(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    results = _run_parallel(
        [_cmd(store.path, "claim-one", worker=f"w{i}", job_id=job_id) for i in range(8)]
    )
    payloads = [_payload(result) for result in results]
    winners = [payload for payload in payloads if payload["ok"]]
    losers = [payload for payload in payloads if not payload["ok"]]
    assert len(winners) == 1
    assert len(losers) == 7
    assert {payload["error"] for payload in losers} <= {"ClaimLost", "IllegalTransition"}
    record = store.get(job_id)
    assert record.state == js.STATE_RUNNING
    assert record.attempt_number == 1
    assert len(store.attempts(job_id)) == 1


def test_multiprocess_claim_drain_no_duplicates(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_ids = [
        store.enqueue(_ctx(params={"i": index}), payload_hash=f"P{index}", now=T0).job_id
        for index in range(60)
    ]
    job_file = tmp_path / "jobs.json"
    job_file.write_text(json.dumps(job_ids), encoding="utf-8")
    results = _run_parallel(
        [
            _cmd(store.path, "claim-drain", worker=f"w{i}", job_ids=str(job_file))
            for i in range(4)
        ]
    )
    payloads = [_payload(result) for result in results]
    claimed = [job_id for payload in payloads for job_id in payload["claimed"]]
    assert len(claimed) == 60
    assert len(set(claimed)) == 60
    assert all(payload["errors"] == [] for payload in payloads)
    states = store.counts_by_state()
    assert states == {"RUNNING": 60}
    assert all(record.attempt_number == 1 for record in [store.get(job_id) for job_id in job_ids])


def test_multiprocess_claim_terminal_all_lose(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job_id, worker_id="original", now=T0)
    store.succeed(job_id, worker_id="original", now=T0)
    results = _run_parallel(
        [_cmd(store.path, "claim-one", worker=f"w{i}", job_id=job_id) for i in range(4)]
    )
    payloads = [_payload(result) for result in results]
    assert all(not payload["ok"] for payload in payloads)
    assert {payload["error"] for payload in payloads} == {"IllegalTransition"}
    assert store.get(job_id).state == js.STATE_SUCCEEDED


# ---------------------------------------------------------------- crash


def test_process_crash_after_claim_is_recoverable(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    result = _run(_cmd(store.path, "crash-after-claim", worker="crasher", job_id=job_id))
    assert result.returncode == 17
    record = store.get(job_id)
    assert record.state == js.STATE_RUNNING
    assert record.lease_owner == "crasher"
    recovered = store.recover_stale_running(now=T0 + timedelta(minutes=5))
    assert [item.job_id for item in recovered] == [job_id]
    assert store.get(job_id).state == js.STATE_RETRY_WAIT
    assert store.get(job_id).attempt_number == 1


def test_process_crash_during_uncommitted_claim_rolls_back(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    env = dict(**__import__("os").environ)
    env["PYTHONPATH"] = str(ROOT / "backend")
    process = subprocess.Popen(
        _cmd(store.path, "uncommitted-claim-hang", worker="crasher", job_id=job_id),
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout is not None
        line = process.stdout.readline()
        if not line.strip():
            stderr = process.stderr.read() if process.stderr is not None else ""
            pytest.fail(f"worker 未输出 ready：stderr={stderr}")
        assert json.loads(line)["uncommitted"] is True
        process.kill()
        process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
    record = store.get(job_id)
    assert record.state == js.STATE_SCHEDULED
    assert record.attempt_number == 0
    assert store.attempts(job_id) == []


# ---------------------------------------------------------------- lock


def test_multiprocess_db_lock_is_busy_not_corrupt(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    env = dict(**__import__("os").environ)
    env["PYTHONPATH"] = str(ROOT / "backend")
    holder = subprocess.Popen(
        _cmd(store.path, "hold-lock", worker="holder", count=3),
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout is not None
        line = holder.stdout.readline()
        assert json.loads(line)["locked"] is True
        result = _run(
            _cmd(store.path, "claim-one", worker="blocked", job_id=job_id, busy_timeout_ms=100),
            timeout=60,
        )
        payload = _payload(result)
        assert payload["ok"] is False
        assert payload["error"] == "StoreBusy"
        assert store.get(job_id).state == js.STATE_SCHEDULED
    finally:
        holder.communicate(timeout=60)


# ---------------------------------------------------------------- backup / restore


def test_backup_restore_preserves_lease_and_attempt(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_id = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    result = _run(_cmd(store.path, "claim-one", worker="w-restore", job_id=job_id))
    assert _payload(result)["ok"] is True
    backup = tmp_path / "restored.db"
    shutil.copy2(store.path, backup)
    restored = js.open_job_store(backup)
    record = restored.get(job_id)
    assert record.state == js.STATE_RUNNING
    assert record.attempt_number == 1
    assert record.lease_owner == "w-restore"
    assert len(restored.attempts(job_id)) == 1
    assert restored.verify_transition_chain(job_id)["valid"] is True


def test_no_duplicate_results_after_parallel_claims(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job_ids = [
        store.enqueue(_ctx(params={"i": index}), payload_hash=f"Q{index}", now=T0).job_id
        for index in range(30)
    ]
    job_file = tmp_path / "jobs.json"
    job_file.write_text(json.dumps(job_ids), encoding="utf-8")
    _run_parallel(
        [_cmd(store.path, "claim-drain", worker=f"w{i}", job_ids=str(job_file)) for i in range(3)]
    )
    for job_id in job_ids:
        attempts = store.attempts(job_id)
        assert len(attempts) == 1
        assert attempts[0]["attempt_number"] == 1


def test_multiprocess_unknown_job_rejected(tmp_path: Path) -> None:
    store = _store(tmp_path)
    result = _run(_cmd(store.path, "claim-one", worker="w", job_id="job-missing"))
    payload = _payload(result)
    assert payload["ok"] is False
    assert payload["error"] == "JobNotFound"
