"""M6.7.7 B11：Artifact ledger 多进程登记、回滚与崩溃恢复。"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from app.services.trend_engine import artifact_key_provider as kp
from app.services.trend_engine import artifact_ledger as al

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
WORKER = ROOT / "scripts/m677_ledger_worker.py"


def _ledger(tmp_path: Path, name: str = "ledger.db") -> al.ArtifactLedger:
    return al.ArtifactLedger(tmp_path / name, create=True)


def _cmd(db: Path, mode: str, **kwargs) -> list[str]:
    command = [PYTHON, str(WORKER), "--db", str(db), "--mode", mode]
    for key, value in kwargs.items():
        command.extend([f"--{key.replace('_', '-')}", str(value)])
    return command


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "backend")
    return env


def _run(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, env=_env(), capture_output=True, text=True, timeout=timeout)


def _payload(process: subprocess.CompletedProcess) -> dict:
    lines = [line for line in process.stdout.splitlines() if line.strip()]
    assert lines, process.stderr
    return json.loads(lines[-1])


def _parallel(commands: list[list[str]]) -> list[subprocess.CompletedProcess]:
    processes = [
        subprocess.Popen(
            cmd, cwd=ROOT, env=_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        for cmd in commands
    ]
    results = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=180)
        results.append(subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr))
    return results


def test_multiprocess_same_artifact_single_registration(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    results = _parallel(
        [_cmd(ledger.path, "register-same", worker=f"w{i}") for i in range(4)]
    )
    payloads = [_payload(result) for result in results]
    assert sum(1 for payload in payloads if payload.get("created")) == 1
    assert len(ledger.entries()) == 1
    assert ledger.verify_chain()["valid"] is True


def test_multiprocess_conflicting_hash_one_wins(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    results = _parallel(
        [
            _cmd(ledger.path, "register-conflict", worker="w1", hash="A"),
            _cmd(ledger.path, "register-conflict", worker="w2", hash="B"),
        ]
    )
    payloads = [_payload(result) for result in results]
    created = [payload for payload in payloads if payload.get("created")]
    conflicts = [payload for payload in payloads if payload.get("conflict")]
    assert len(created) == 1
    assert len(conflicts) == 1
    assert len(ledger.entries()) == 1


def test_multiprocess_distinct_registrations_chain_valid(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    results = _parallel(
        [_cmd(ledger.path, "register-distinct", worker=f"w{i}", count=10) for i in range(3)]
    )
    payloads = [_payload(result) for result in results]
    sequences = [sequence for payload in payloads for sequence in payload["sequences"]]
    assert sorted(sequences) == list(range(1, 31))
    assert len(set(sequences)) == 30
    assert ledger.verify_chain() == {"valid": True, "reason": "OK", "entries": 30}


def test_uncommitted_append_rolls_back_on_kill(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    process = subprocess.Popen(
        _cmd(ledger.path, "append-uncommitted", worker="crasher"),
        cwd=ROOT,
        env=_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout is not None
        line = process.stdout.readline()
        assert json.loads(line)["uncommitted"] is True
        process.kill()
        process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
    assert ledger.entries() == []
    assert ledger.verify_chain() == {"valid": True, "reason": "OK", "entries": 0}


def test_backup_restore_and_stale_snapshot(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path, "backup.db")
    ledger.register(
        artifact_id="a1",
        manifest_hash="M",
        artifact_hash="A",
        key_id="k1",
        signature_algorithm="HMAC-SHA256",
    )
    snapshot = tmp_path / "snapshot.db"
    shutil.copy2(ledger.path, snapshot)
    ledger.register(
        artifact_id="a2",
        manifest_hash="M",
        artifact_hash="B",
        key_id="k1",
        signature_algorithm="HMAC-SHA256",
    )
    restored = al.ArtifactLedger(snapshot)
    assert restored.verify_chain()["valid"] is True
    assert restored.lookup("a2") is None
    assert restored.lookup("a1") is not None


def test_chain_detects_middle_tamper(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path, "tamper.db")
    for index in range(3):
        ledger.register(
            artifact_id=f"a{index}",
            manifest_hash="M",
            artifact_hash=f"A{index}",
            key_id="k1",
            signature_algorithm="HMAC-SHA256",
        )
    connection = sqlite3.connect(str(ledger.path))
    try:
        connection.execute("DROP TRIGGER ledger_no_update")
        connection.execute("UPDATE ledger_entries SET artifact_hash='X' WHERE artifact_id='a1'")
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(al.LedgerIntegrityError):
        al.ArtifactLedger(ledger.path)


def test_head_rollback_detection(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path, "rollback.db")
    for index in range(2):
        ledger.register(
            artifact_id=f"a{index}",
            manifest_hash="M",
            artifact_hash=f"A{index}",
            key_id="k1",
            signature_algorithm="HMAC-SHA256",
        )
    connection = sqlite3.connect(str(ledger.path))
    try:
        connection.execute("DROP TRIGGER ledger_no_delete")
        connection.execute("DELETE FROM ledger_entries WHERE artifact_id='a1'")
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(al.LedgerIntegrityError):
        al.ArtifactLedger(ledger.path)


def test_key_revoke_race_with_verify() -> None:
    provider = kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=b"synthetic")])
    signature = provider.sign("k1", b"payload")
    provider.revoke("k1")
    with pytest.raises(kp.KeyRevoked):
        provider.verify("k1", b"payload", signature)


def test_retired_key_policy_is_explicit() -> None:
    provider = kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=b"synthetic")])
    signature = provider.sign("k1", b"payload")
    provider.rotate("k2", b"synthetic-2")
    assert provider.verify("k1", b"payload", signature) is True
    with pytest.raises(kp.KeyRevoked):
        provider.verify("k1", b"payload", signature, allow_retired=False)
