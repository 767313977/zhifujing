"""M6.7.4 B8：data_revision 深度 disposable DB 故障注入（18 项）。

只用 `tmp_path` 下的一次性 SQLite；不接触四个原始研究库，也不接触任何 staging。
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.services import data_revision
from app.services.trend_engine.cache_identity import build_guarded_feature_key, resolve_db_identity

TABLES = {
    "stock_daily": "CREATE TABLE stock_daily (id INTEGER PRIMARY KEY AUTOINCREMENT, value INTEGER NOT NULL CHECK(value >= 0))",
    "stock_basic": "CREATE TABLE stock_basic (id INTEGER PRIMARY KEY, value INTEGER)",
    "stock_universe": "CREATE TABLE stock_universe (id INTEGER PRIMARY KEY, value INTEGER)",
    "trade_calendar": "CREATE TABLE trade_calendar (id INTEGER PRIMARY KEY, value INTEGER)",
    "rps_daily": "CREATE TABLE rps_daily (id INTEGER PRIMARY KEY, value INTEGER)",
    "sector_daily": "CREATE TABLE sector_daily (id INTEGER PRIMARY KEY, value INTEGER)",
    "sector_member": "CREATE TABLE sector_member (id INTEGER PRIMARY KEY, value INTEGER)",
    "sector_member_backfill": "CREATE TABLE sector_member_backfill (id INTEGER PRIMARY KEY, value INTEGER)",
}


def _create_tables(path: Path) -> None:
    with sqlite3.connect(path) as conn:
        for statement in TABLES.values():
            conn.execute(statement)


def _session(path: Path) -> Session:
    engine = create_engine(f"sqlite:///{path}", future=True)
    return Session(engine)


def _with_session(path: Path, action):
    engine = create_engine(f"sqlite:///{path}", future=True)
    try:
        with Session(engine) as session:
            return action(session)
    finally:
        engine.dispose()


def _install(path: Path) -> str:
    return _with_session(path, data_revision.install)


def _revision(path: Path, domain: str = "stock_daily") -> int:
    with sqlite3.connect(path) as conn:
        row = conn.execute("SELECT revision FROM data_revision WHERE domain = ?", (domain,)).fetchone()
        return int(row[0]) if row else -1


def _status(path: Path):
    return _with_session(path, data_revision.status)


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    path = tmp_path / "m674_fault.db"
    _create_tables(path)
    _install(path)
    return path


def test_01_commit_advances_revision(db: Path) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
        conn.commit()
    assert _revision(db) == 1


def test_02_rollback_leaves_revision_unchanged(db: Path) -> None:
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
    conn.rollback()
    conn.close()
    assert _revision(db) == 0


def test_03_savepoint_rollback_only_counts_kept_rows(db: Path) -> None:
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
    conn.execute("SAVEPOINT sp")
    conn.execute("INSERT INTO stock_daily(value) VALUES (2)")
    conn.execute("ROLLBACK TO sp")
    conn.execute("RELEASE sp")
    conn.commit()
    conn.close()
    assert _revision(db) == 1


def test_04_bulk_import_failure_rolls_back_whole_batch(db: Path) -> None:
    conn = sqlite3.connect(db)
    try:
        for value in (1, 2, 3):
            conn.execute("INSERT INTO stock_daily(value) VALUES (?)", (value,))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO stock_daily(value) VALUES (-1)")
        conn.rollback()
    finally:
        conn.close()
    assert _revision(db) == 0


def test_05_multi_connection_writes_accumulate(db: Path) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA journal_mode=WAL")

    def worker(worker_id: int) -> None:
        for attempt in range(10):
            conn = sqlite3.connect(db, timeout=10)
            conn.execute("PRAGMA busy_timeout=5000")
            try:
                for offset in range(5):
                    conn.execute("INSERT INTO stock_daily(value) VALUES (?)", (worker_id * 10 + offset,))
                conn.commit()
                return
            except sqlite3.OperationalError:
                conn.rollback()
                time.sleep(0.05 * (attempt + 1))
            finally:
                conn.close()
        raise AssertionError("writer 始终拿不到锁")

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert _revision(db) == 15


def test_06_writer_crash_without_commit_leaves_no_revision(db: Path) -> None:
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
    conn.close()  # 未 commit，等价于进程异常退出
    assert _revision(db) == 0


def test_07_interrupted_migration_is_not_ready_then_reinstall_repairs(tmp_path: Path) -> None:
    path = tmp_path / "m674_interrupted.db"
    _create_tables(path)
    with sqlite3.connect(path) as conn:
        conn.execute(data_revision._TABLE_SQL)  # noqa: SLF001 - 故障注入需要半成品状态
        conn.execute(data_revision._META_SQL)  # noqa: SLF001
        conn.execute("INSERT INTO data_revision_meta(key, value) VALUES ('db_uuid', 'half')")
        conn.execute(
            data_revision._trigger_sql("stock_daily", "stock_daily")[0]  # noqa: SLF001
        )
    state = _status(path)
    assert state.ready is False
    _install(path)
    assert _status(path).ready is True


def test_08_missing_trigger_blocks_then_reinstall_restores(db: Path) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TRIGGER trg_stock_daily_ai")
    assert _status(db).ready is False
    _install(db)
    assert _status(db).ready is True


def test_09_wal_backup_preserves_revision(db: Path, tmp_path: Path) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
        conn.commit()
    backup = tmp_path / "m674_backup.db"
    with sqlite3.connect(db) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    assert _revision(backup) == 1
    assert _status(backup).ready is True


def test_10_restore_copy_keeps_revision_and_identity(db: Path, tmp_path: Path) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
        conn.commit()
    restored = tmp_path / "m674_restored.db"
    with sqlite3.connect(db) as source, sqlite3.connect(restored) as target:
        source.backup(target)
    assert _revision(restored) == 1
    # 文件身份必然不同；revision 版本向量必须一致
    assert _with_session(db, data_revision.status).version == _with_session(restored, data_revision.status).version
    assert _with_session(db, resolve_db_identity) != _with_session(restored, resolve_db_identity)


def test_11_revision_stays_monotonic_after_restore(db: Path, tmp_path: Path) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
        conn.commit()
    restored = tmp_path / "m674_restored2.db"
    with sqlite3.connect(db) as source, sqlite3.connect(restored) as target:
        source.backup(target)
    with sqlite3.connect(restored) as conn:
        conn.execute("INSERT INTO stock_daily(value) VALUES (2)")
        conn.commit()
    assert _revision(restored) == 2


def test_12_corrupted_revision_row_fails_closed(db: Path) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE data_revision SET revision = 'oops' WHERE domain = 'stock_daily'")
        conn.commit()
    state = _status(db)
    assert state.ready is False
    assert "损坏" in state.reason


def test_13_missing_revision_row_fails_closed(db: Path) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM data_revision WHERE domain = 'stock_daily'")
        conn.commit()
    state = _status(db)
    assert state.ready is False
    assert "缺失" in state.reason


def test_14_cache_identity_follows_revision(db: Path) -> None:
    def key() -> str:
        return _with_session(
            db,
            lambda session: build_guarded_feature_key(
                session,
                params={"x": 1},
                price_domain="SYNTHETIC_RETURN_CHAIN",
                algorithm_version="v1",
            ),
        )

    before = key()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
        conn.commit()
    assert key() != before


def test_15_readonly_connection_cannot_advance_revision(db: Path) -> None:
    before = _revision(db)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
    conn.close()
    assert _revision(db) == before


def test_16_empty_transaction_does_not_advance(db: Path) -> None:
    conn = sqlite3.connect(db)
    conn.execute("BEGIN")
    conn.commit()
    conn.close()
    assert _revision(db) == 0


def test_17_multiple_dml_in_one_transaction_increments_per_row(db: Path) -> None:
    conn = sqlite3.connect(db)
    for value in (1, 2, 3):
        conn.execute("INSERT INTO stock_daily(value) VALUES (?)", (value,))
    conn.commit()
    conn.close()
    assert _revision(db) == 3


def test_18_failed_commit_leaves_no_false_revision(db: Path) -> None:
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO stock_daily(value) VALUES (-1)")
    conn.rollback()
    conn.close()
    assert _revision(db) == 0


# ---------------------------------------------------------------- 预检脚本（只读）

ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT_PATH = ROOT / "reports/trend_engine/m674/08-data-revision-preflight.py"


def _preflight():
    import importlib.util

    spec = importlib.util.spec_from_file_location("m674_preflight", PREFLIGHT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_preflight_rejects_four_protected_databases(tmp_path: Path) -> None:
    module = _preflight()
    for name in ("b1_research.db", "history.db", "b2_final_snapshot.db", "fupan.db"):
        with pytest.raises(module.PreflightRejected):
            module.assert_disposable(tmp_path / name)


def test_preflight_rejects_existing_staging(tmp_path: Path) -> None:
    module = _preflight()
    staged = tmp_path / "backend/data/m64_staging/batch/x.db"
    with pytest.raises(module.PreflightRejected):
        module.assert_disposable(staged)


def test_preflight_rejects_unmarked_database(monkeypatch, tmp_path: Path) -> None:
    module = _preflight()
    monkeypatch.setattr(module, "DISPOSABLE_MARKERS", ("m674", "disposable"))
    with pytest.raises(module.PreflightRejected):
        module.assert_disposable(tmp_path / "random.db")


def test_preflight_accepts_disposable_and_reports_ready(db: Path) -> None:
    module = _preflight()
    payload = module.inspect(db)
    assert payload["ready"] is True
    assert payload["db_uuid_present"] is True
    assert module.main(["--db", str(db)]) == 0


def test_preflight_never_creates_missing_file(tmp_path: Path) -> None:
    module = _preflight()
    missing = tmp_path / "m674_missing.db"
    payload = module.inspect(missing)
    assert payload["exists"] is False
    assert missing.exists() is False


def test_preflight_is_read_only(db: Path) -> None:
    import hashlib

    module = _preflight()
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    module.inspect(db)
    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert before == after
