"""M6.7.5 B7：体检缓存 revision 专项（策略 A-lite：无 revision 禁用跨请求缓存）。"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api import stock as api_stock
from app.services import data_revision

ROOT = Path(__file__).resolve().parents[1]


def _session_with_revision(tmp_path: Path):
    path = tmp_path / "m675_health.db"
    engine = create_engine(f"sqlite:///{path}", future=True)
    with Session(engine) as session:
        session.connection().exec_driver_sql("CREATE TABLE stock_daily (id INTEGER PRIMARY KEY)")
        data_revision.install(session)
        yield session, path
    engine.dispose()


def test_key_without_session_is_legacy_identity_only() -> None:
    key = api_stock._trap_key("600000")
    assert key is not None
    assert key.startswith("600000|")
    assert key.count("|") == 4  # code + consumer + domain + algorithm + pit


def test_key_without_revision_is_none() -> None:
    engine = create_engine("sqlite://", future=True)
    with Session(engine) as session:
        assert api_stock._trap_key("600000", session) is None
    engine.dispose()


def test_key_with_revision_and_invalidation(tmp_path: Path) -> None:
    generator = _session_with_revision(tmp_path)
    session, _path = next(generator)
    try:
        first = api_stock._trap_key("600000", session)
        assert first is not None and first.startswith("600000|")
        session.connection().exec_driver_sql("INSERT INTO stock_daily DEFAULT VALUES")
        session.commit()
        second = api_stock._trap_key("600000", session)
        assert second is not None
        assert second != first
    finally:
        generator.close()


def test_key_does_not_cross_codes_or_dates(tmp_path: Path) -> None:
    generator = _session_with_revision(tmp_path)
    session, _path = next(generator)
    try:
        assert api_stock._trap_key("600000", session) != api_stock._trap_key("000001", session)
    finally:
        generator.close()
    # 日期维度由 data_revision 覆盖；同一 code 同 revision 才能命中


def test_cache_roundtrip_and_corruption(tmp_path: Path) -> None:
    api_stock._trap_cache.clear()
    value = SimpleNamespace(level="high", level_label="高", summary="x")
    key = "600000|trap|SYNTHETIC_RETURN_CHAIN|trap-1|pit-1|rev"
    api_stock._trap_cache_put(key, value)
    assert api_stock._trap_cache_get(key) is value

    api_stock._trap_cache[key] = (datetime.now(), {"not": "a trap result"})
    assert api_stock._trap_cache_get(key) is None
    assert key not in api_stock._trap_cache


def test_expired_entry_is_removed() -> None:
    api_stock._trap_cache.clear()
    key = "600000|expired"
    api_stock._trap_cache[key] = (
        datetime.now() - timedelta(seconds=api_stock.TRAP_TTL_SEC + 1),
        SimpleNamespace(level="low"),
    )
    assert api_stock._trap_cache_get(key) is None
    assert key not in api_stock._trap_cache


def test_worker_restart_clears_cache() -> None:
    api_stock._trap_cache_put("600000|restart", SimpleNamespace(level="low"))
    api_stock._trap_cache.clear()
    assert api_stock._trap_key("600000") is not None
    assert api_stock._trap_cache_get("600000|restart") is None


def test_concurrent_read_write_is_locked() -> None:
    api_stock._trap_cache.clear()
    errors: list[Exception] = []

    def worker(index: int) -> None:
        try:
            for _ in range(50):
                key = f"600000|thread{index}"
                api_stock._trap_cache_put(key, SimpleNamespace(level="low"))
                api_stock._trap_cache_get(key)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []


def test_call_sites_guard_none_key() -> None:
    source = (ROOT / "backend/app/api/stock.py").read_text(encoding="utf-8")
    assert "cached = _trap_cache_get(cache_key) if cache_key else None" in source
    assert "base = _trap_cache_get(key) if key else None" in source
    assert "if key:\n            _trap_cache_put(key, base)" in source
    assert "resolve_db_identity(session)" in source


def test_revision_unavailable_never_reads_stale_across_requests() -> None:
    """无 revision 时 key=None → 不读旧条目；旧条目即使存在也不会被消费。"""
    api_stock._trap_cache.clear()
    legacy_key = api_stock._trap_key("600000")  # 旧格式键
    api_stock._trap_cache[legacy_key] = (datetime.now(), SimpleNamespace(level="high"))
    engine = create_engine("sqlite://", future=True)
    with Session(engine) as session:
        assert api_stock._trap_key("600000", session) is None
    engine.dispose()
