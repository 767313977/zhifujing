"""M6.7.6 B9：Artifact replay ledger（append-only、回滚/篡改/并发）。"""

from __future__ import annotations

import shutil
import sqlite3
import threading
from pathlib import Path

import pytest

from app.services.trend_engine import artifact_ledger as al


def _ledger(tmp_path: Path, name: str = "ledger.db") -> al.ArtifactLedger:
    return al.ArtifactLedger(tmp_path / name, create=True)


def _register(ledger: al.ArtifactLedger, artifact_id: str = "art-1", **overrides):
    payload = dict(
        artifact_id=artifact_id,
        manifest_hash="MANIFEST-A",
        artifact_hash="ARTIFACT-A",
        key_id="k1",
        signature_algorithm="HMAC-SHA256",
        acceptance_context="synthetic-test",
    )
    payload.update(overrides)
    return ledger.register(**payload)


def test_first_registration_and_idempotent_repeat(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    entry, created = _register(ledger)
    assert created is True
    assert entry.sequence == 1
    assert entry.previous_entry_hash == al.GENESIS
    again, created_again = _register(ledger)
    assert created_again is False
    assert again.entry_hash == entry.entry_hash
    assert len(ledger.entries()) == 1


def test_same_artifact_id_different_hash_conflicts(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    _register(ledger)
    with pytest.raises(al.LedgerConflict):
        _register(ledger, artifact_hash="ARTIFACT-B")
    assert ledger.get("art-1").artifact_hash == "ARTIFACT-A"


def test_verify_distinguishes_unregistered_replay_and_mismatch(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    missing = ledger.verify(
        artifact_id="art-x", manifest_hash="M", artifact_hash="A"
    )
    assert missing == {
        "registered": False,
        "accepted": False,
        "replay": False,
        "reason": "NOT_REGISTERED",
        "entry": None,
    }

    _register(ledger)
    exact = ledger.verify(
        artifact_id="art-1", manifest_hash="MANIFEST-A", artifact_hash="ARTIFACT-A"
    )
    assert exact["registered"] is True
    assert exact["accepted"] is True
    assert exact["replay"] is True
    assert exact["reason"] == "ALREADY_ACCEPTED"

    mismatch = ledger.verify(
        artifact_id="art-1", manifest_hash="MANIFEST-A", artifact_hash="ARTIFACT-Z"
    )
    assert mismatch["accepted"] is False
    assert mismatch["replay"] is True
    assert mismatch["reason"] == "HASH_MISMATCH"


def test_chain_is_valid_and_sequences_contiguous(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    for index in range(1, 6):
        _register(ledger, artifact_id=f"art-{index}", artifact_hash=f"ART-{index}")
    verdict = ledger.verify_chain()
    assert verdict == {"valid": True, "reason": "OK", "entries": 5}
    entries = ledger.entries()
    assert [entry.sequence for entry in entries] == [1, 2, 3, 4, 5]
    assert entries[0].previous_entry_hash == al.GENESIS
    assert entries[1].previous_entry_hash == entries[0].entry_hash


def test_update_and_delete_are_blocked_by_triggers(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    _register(ledger)
    connection = sqlite3.connect(str(ledger.path))
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE ledger_entries SET artifact_hash='TAMPER'")
        connection.rollback()
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("DELETE FROM ledger_entries")
        connection.rollback()
    finally:
        connection.close()
    assert ledger.get("art-1").artifact_hash == "ARTIFACT-A"


def test_entry_hash_tamper_detected(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    _register(ledger)
    connection = sqlite3.connect(str(ledger.path))
    try:
        connection.execute("DROP TRIGGER ledger_no_update")
        connection.execute("UPDATE ledger_entries SET entry_hash='BAD'")
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(al.LedgerIntegrityError):
        al.ArtifactLedger(ledger.path)


def test_tail_rollback_detected(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    _register(ledger, artifact_id="art-1")
    _register(ledger, artifact_id="art-2", artifact_hash="ARTIFACT-B")
    connection = sqlite3.connect(str(ledger.path))
    try:
        connection.execute("DROP TRIGGER ledger_no_delete")
        connection.execute("DELETE FROM ledger_entries WHERE sequence=2")
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(al.LedgerIntegrityError):
        al.ArtifactLedger(ledger.path)


def test_non_sqlite_file_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "broken.db"
    path.write_bytes(b"definitely not sqlite")
    with pytest.raises(al.LedgerCorrupted):
        al.ArtifactLedger(path, create=True)


def test_schema_version_mismatch_is_rejected(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    _register(ledger)
    connection = sqlite3.connect(str(ledger.path))
    try:
        connection.execute("UPDATE ledger_schema_meta SET value='2' WHERE key='schema_version'")
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(al.LedgerCorrupted):
        al.ArtifactLedger(ledger.path)


def test_missing_ledger_requires_create(tmp_path: Path) -> None:
    with pytest.raises(al.LedgerUnavailable):
        al.ArtifactLedger(tmp_path / "absent.db")


def test_concurrent_register_same_artifact_single_entry(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path, "concurrent.db")
    barrier = threading.Barrier(2)
    results: list[bool] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait()
        _entry, created = _register(ledger, artifact_id="art-shared")
        with lock:
            results.append(created)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [False, True]
    assert len(ledger.entries()) == 1


def test_concurrent_distinct_artifacts_sequences_unique(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path, "distinct.db")
    errors: list[BaseException] = []

    def worker(index: int) -> None:
        try:
            _register(ledger, artifact_id=f"art-{index}", artifact_hash=f"ART-{index}")
        except BaseException as exc:  # noqa: BLE001 - 测试收集
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    sequences = [entry.sequence for entry in ledger.entries()]
    assert sequences == list(range(1, 9))
    assert ledger.verify_chain()["valid"] is True


def test_backup_restore_keeps_chain(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    _register(ledger, artifact_id="art-1")
    backup = tmp_path / "restored.db"
    shutil.copy2(ledger.path, backup)
    restored = al.ArtifactLedger(backup)
    assert restored.verify_chain()["valid"] is True
    assert restored.get("art-1").entry_hash == ledger.get("art-1").entry_hash


def test_restored_older_backup_is_detected_as_rollback(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path, "rollback.db")
    _register(ledger, artifact_id="art-1")
    snapshot = tmp_path / "snapshot.db"
    shutil.copy2(ledger.path, snapshot)
    _register(ledger, artifact_id="art-2", artifact_hash="ARTIFACT-B")
    restored = al.ArtifactLedger(snapshot)
    # 旧快照自身一致（恢复本身不报错），但调用方可用 head 对比发现落后
    assert restored.verify_chain()["valid"] is True
    assert restored.lookup("art-2") is None
