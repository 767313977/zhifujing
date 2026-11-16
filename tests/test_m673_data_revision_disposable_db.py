"""M6.7.3 B6：data_revision 只在 disposable SQLite 上验证。"""

from __future__ import annotations

import shutil

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from app.services import data_revision as dr


def _revision(session: Session, domain: str = "stock_daily") -> int:
    return int(
        session.execute(text("SELECT revision FROM data_revision WHERE domain = :d"), {"d": domain}).scalar_one()
    )


@pytest.fixture()
def disposable(tmp_path):
    db = tmp_path / "disposable.db"
    engine = create_engine(f"sqlite:///{db}")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE stock_daily (trade_date DATE, code TEXT)")
    yield engine, db
    engine.dispose()


def test_install_is_idempotent_and_ready(disposable) -> None:
    engine, _db = disposable
    with Session(engine) as session:
        first = dr.install(session)
        second = dr.install(session)
        assert first == second
        state = dr.status(session)
        assert state.ready is True
        assert _revision(session) == 0


def test_insert_update_delete_advance_revision(disposable) -> None:
    engine, _db = disposable
    with Session(engine) as session:
        dr.install(session)
        session.execute(text("INSERT INTO stock_daily VALUES ('2026-11-13','600000')"))
        session.commit()
        assert _revision(session) == 1
        session.execute(text("UPDATE stock_daily SET code = '600001'"))
        session.commit()
        assert _revision(session) == 2
        session.execute(text("DELETE FROM stock_daily"))
        session.commit()
        assert _revision(session) == 3


def test_rollback_does_not_leave_revision(disposable) -> None:
    engine, _db = disposable
    with Session(engine) as session:
        dr.install(session)
        before = _revision(session)
        session.execute(text("INSERT INTO stock_daily VALUES ('2026-11-13','600000')"))
        session.rollback()
        assert _revision(session) == before


def test_multiple_writes_same_transaction_are_counted(disposable) -> None:
    engine, _db = disposable
    with Session(engine) as session:
        dr.install(session)
        session.execute(text("INSERT INTO stock_daily VALUES ('2026-11-13','600000')"))
        session.execute(text("INSERT INTO stock_daily VALUES ('2026-11-13','600001')"))
        session.commit()
        assert _revision(session) == 2


def test_backup_restore_keeps_identity_and_version(disposable) -> None:
    engine, db = disposable
    with Session(engine) as session:
        dr.install(session)
        session.execute(text("INSERT INTO stock_daily VALUES ('2026-11-13','600000')"))
        session.commit()
        before = dr.status(session)
    backup = db.with_suffix(".backup.db")
    shutil.copy2(db, backup)
    # 用备份覆盖当前文件（Windows 下不能删除仍被连接池持有的文件）
    shutil.copy2(backup, db)
    with Session(engine) as session:
        after = dr.status(session)
    assert after.ready is True
    assert after.identity == before.identity
    assert after.version == before.version


def test_readonly_connection_does_not_change_revision(disposable) -> None:
    engine, db = disposable
    with Session(engine) as session:
        dr.install(session)
        session.execute(text("INSERT INTO stock_daily VALUES ('2026-11-13','600000')"))
        session.commit()
        before = _revision(session)
    readonly = create_engine(f"sqlite:///{db.as_posix()}")

    @event.listens_for(readonly, "connect")
    def _query_only(dbapi_connection, _record):  # noqa: ANN001
        dbapi_connection.execute("PRAGMA query_only=ON")

    with Session(readonly) as session:
        state = dr.status(session)
        assert state.ready is True
        assert _revision(session) == before
    readonly.dispose()


def test_partial_trigger_install_is_detected_and_recoverable(disposable) -> None:
    engine, _db = disposable
    with Session(engine) as session:
        dr.install(session)
        session.execute(text("DROP TRIGGER trg_stock_daily_ai"))
        session.commit()
        assert dr.status(session).ready is False
        dr.install(session)
        assert dr.status(session).ready is True


def test_uninstall_restores_not_installed(disposable) -> None:
    engine, _db = disposable
    with Session(engine) as session:
        dr.install(session)
        dr.uninstall(session)
        assert dr.status(session).ready is False
        assert dr.installed(session) is False


def test_cache_key_changes_with_revision(disposable) -> None:
    from app.services.trend_engine import cache_identity as ci

    engine, _db = disposable
    with Session(engine) as session:
        dr.install(session)
        first = ci.resolve_db_identity(session)
        session.execute(text("INSERT INTO stock_daily VALUES ('2026-11-13','600000')"))
        session.commit()
        second = ci.resolve_db_identity(session)
    assert first != second
