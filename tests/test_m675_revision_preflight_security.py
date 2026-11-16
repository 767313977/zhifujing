"""M6.7.5 B12：data_revision 预检安全与 disposable 恢复演练。"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.services import data_revision

ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT_PATH = ROOT / "reports/trend_engine/m674/08-data-revision-preflight.py"


def _preflight():
    spec = importlib.util.spec_from_file_location("m675_preflight", PREFLIGHT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _create_db(path: Path) -> None:
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE stock_daily (id INTEGER PRIMARY KEY AUTOINCREMENT, value INTEGER)")
        conn.execute("CREATE TABLE stock_basic (id INTEGER PRIMARY KEY, value INTEGER)")


def _install(path: Path) -> str:
    engine = create_engine(f"sqlite:///{path}", future=True)
    try:
        with Session(engine) as session:
            return data_revision.install(session)
    finally:
        engine.dispose()


def _status(path: Path):
    engine = create_engine(f"sqlite:///{path}", future=True)
    try:
        with Session(engine) as session:
            return data_revision.status(session)
    finally:
        engine.dispose()


def _revision(path: Path, domain: str = "stock_daily") -> int:
    with sqlite3.connect(path) as conn:
        row = conn.execute("SELECT revision FROM data_revision WHERE domain=?", (domain,)).fetchone()
        return int(row[0]) if row else -1


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def test_preflight_rejects_uri_symlink_hardlink_and_traversal(tmp_path: Path, monkeypatch) -> None:
    module = _preflight()
    with pytest.raises(module.PreflightRejected):
        module.assert_disposable("file:m674.db?mode=ro")
    with pytest.raises(module.PreflightRejected):
        module.assert_disposable(tmp_path / ".." / "m674_escape.db")

    real = tmp_path / "m674_real.db"
    _create_db(real)
    link = tmp_path / "m674_link.db"
    try:
        os.symlink(real, link)
        with pytest.raises(module.PreflightRejected):
            module.assert_disposable(link)
    except (OSError, NotImplementedError):
        pass

    hard = tmp_path / "m674_hard.db"
    try:
        os.link(real, hard)
        with pytest.raises(module.PreflightRejected):
            module.assert_disposable(hard)
    except (OSError, NotImplementedError):
        pass


def test_preflight_rejects_schema_copy_of_protected_db(tmp_path: Path, monkeypatch) -> None:
    module = _preflight()
    candidate = tmp_path / "m674_copy.db"
    _create_db(candidate)
    fingerprint = module.schema_fingerprint(candidate)
    monkeypatch.setattr(module, "_protected_fingerprints", lambda root: {"fake": fingerprint})
    with pytest.raises(module.PreflightRejected):
        module.assert_disposable(candidate)


def test_env_cannot_override_protected_name(tmp_path: Path, monkeypatch) -> None:
    module = _preflight()
    monkeypatch.setenv("M674_DISPOSABLE_DB", "1")
    monkeypatch.setenv("M675_DISPOSABLE_DB", "1")
    with pytest.raises(module.PreflightRejected):
        module.assert_disposable(tmp_path / "m674" / "b1_research.db")


def test_preflight_is_read_only(tmp_path: Path) -> None:
    module = _preflight()
    path = tmp_path / "m674_readonly.db"
    _create_db(path)
    before = _sha(path)
    module.inspect(path)
    assert _sha(path) == before


def test_full_disposable_drill(tmp_path: Path) -> None:
    module = _preflight()
    db = tmp_path / "m675_drill.db"
    _create_db(db)
    fingerprint_before = module.schema_fingerprint(db)

    # 1 preflight（未安装 → 未就绪但不拒绝）
    report = module.inspect(db)
    assert report["exists"] is True and report["ready"] is False

    # 2 backup
    backup = tmp_path / "m675_drill.backup.db"
    with sqlite3.connect(db) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    backup_sha = _sha(backup)

    # 3 install
    _install(db)
    fingerprint_after = module.schema_fingerprint(db)
    assert fingerprint_before != fingerprint_after
    assert _status(db).ready is True

    # 4 DML + revision
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO stock_daily(value) VALUES (1)")
        conn.commit()
    assert _revision(db) == 1

    # 5 cache invalidation（revision 变化体现在身份 token）
    from app.services.trend_engine.cache_identity import build_guarded_feature_key

    def key() -> str:
        engine = create_engine(f"sqlite:///{db}", future=True)
        try:
            with Session(engine) as session:
                return build_guarded_feature_key(
                    session,
                    params={"x": 1},
                    price_domain="SYNTHETIC_RETURN_CHAIN",
                    algorithm_version="v1",
                )
        finally:
            engine.dispose()

    before_key = key()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO stock_daily(value) VALUES (2)")
        conn.commit()
    assert key() != before_key

    # 6 WAL checkpoint（仅 disposable）
    with sqlite3.connect(db) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA wal_checkpoint(FULL)")

    # 7 backup restore into a new file
    restored = tmp_path / "m675_restored.db"
    restored.write_bytes(backup.read_bytes())
    assert _sha(restored) == backup_sha

    # 8 post-restore verification（备份早于安装 → 未就绪）
    assert module.inspect(restored)["ready"] is False

    # 9 rollback on drill db
    engine = create_engine(f"sqlite:///{db}", future=True)
    try:
        with Session(engine) as session:
            data_revision.uninstall(session)
    finally:
        engine.dispose()
    assert _status(db).ready is False

    # 10 reinstall
    _install(db)
    assert _status(db).ready is True
    assert _revision(db) == 0

    # 11 duplicate install is idempotent
    _install(db)
    assert _revision(db) == 0

    # 12 missing trigger
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TRIGGER trg_stock_daily_ai")
    assert _status(db).ready is False
    _install(db)
    assert _status(db).ready is True

    # 13 corrupted revision row
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE data_revision SET revision='bad' WHERE domain='stock_daily'")
        conn.commit()
    assert _status(db).ready is False
