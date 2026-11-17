"""M6.7.7 B13：故障注入与混沌（全部 disposable）。"""

from __future__ import annotations

import asyncio
import sqlite3
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

from app.api import shadow_gateway as sg
from app.services.trend_engine import artifact_ledger as al
from app.services.trend_engine import artifact_manifest as am
from app.services.trend_engine import disposable_guard as guard
from app.services.trend_engine import job_store as js
from app.services.trend_engine import status_registry as sr

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
WORKER = ROOT / "scripts/m677_job_worker.py"
T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")


def _ctx(**overrides) -> js.st.JobContext:
    base = dict(
        job_type="chaos",
        target_date=date(2026, 11, 17),
        data_revision="rev-1",
        calendar_version="cal-1",
        observed_at=T0,
    )
    base.update(overrides)
    return js.st.JobContext(**base)


def _store(tmp_path: Path) -> js.SqliteJobStore:
    return js.open_job_store(tmp_path / "chaos.db", create=True, busy_timeout_ms=5000)


def test_guard_rejects_protected_paths(tmp_path: Path) -> None:
    with pytest.raises(guard.UnsafeDisposablePath):
        guard.assert_disposable_path("backend/data/fupan.db", allowed_root=tmp_path)
    with pytest.raises(guard.UnsafeDisposablePath):
        guard.assert_disposable_path("file:test.db?mode=ro", allowed_root=tmp_path)
    with pytest.raises(guard.UnsafeDisposablePath):
        guard.assert_disposable_path(Path("C:/Windows/system.db"), allowed_root=tmp_path)
    allowed = tmp_path / "ok.db"
    assert guard.assert_disposable_path(allowed, allowed_root=tmp_path) == allowed.resolve()


def test_guard_rejects_symlink(tmp_path: Path) -> None:
    target = tmp_path / "target.db"
    target.write_text("", encoding="utf-8")
    link = tmp_path / "link.db"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("环境不允许 symlink")
    with pytest.raises(guard.UnsafeDisposablePath):
        guard.assert_disposable_path(link, allowed_root=tmp_path)


def test_random_worker_kill_is_recoverable(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    result = subprocess.run(
        [PYTHON, str(WORKER), "--db", str(store.path), "--mode", "crash-after-claim", "--worker", "killed", "--job-id", job],
        cwd=ROOT,
        env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "backend")},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 17
    assert store.recover_stale_running(now=T0 + timedelta(minutes=5)) != []


def test_db_busy_is_explicit(tmp_path: Path) -> None:
    store = js.open_job_store(tmp_path / "busy.db", create=True, busy_timeout_ms=50)
    blocker = sqlite3.connect(str(store.path), isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(js.StoreBusy):
            store.enqueue(_ctx(), payload_hash="P", now=T0)
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    assert store.counts_by_state() == {}


def test_transaction_rollback_on_kill(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    process = subprocess.Popen(
        [PYTHON, str(WORKER), "--db", str(store.path), "--mode", "uncommitted-claim-hang", "--worker", "k", "--job-id", job],
        cwd=ROOT,
        env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "backend")},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        import json

        line = process.stdout.readline()
        assert json.loads(line)["uncommitted"] is True
        process.kill()
        process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
    assert store.get(job).state == js.STATE_SCHEDULED
    assert store.attempts(job) == []


def test_corrupted_disposable_copy_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "broken.db"
    path.write_bytes(b"not sqlite at all")
    with pytest.raises(js.StoreCorrupted):
        js.open_job_store(path, create=True)


def test_stale_cache_value_is_miss() -> None:
    from app.services.trend_engine import api_cache_runtime as api_cache

    key = api_cache.display_cache_key("x", {})
    assert api_cache.unwrap_cache_value(("old", object()), key=key, query_mode="CURRENT_SNAPSHOT_ONLY") == (False, None)


def test_sink_failure_and_slow_sink() -> None:
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/x")
    async def x() -> dict:
        return {"ok": True}

    sg.configure_sink(lambda _record: (_ for _ in ()).throw(RuntimeError("down")))
    try:
        messages = _call(app, "/x")
    finally:
        sg.reset_sink()
    assert next(m["status"] for m in messages if m["type"] == "http.response.start") == 200


def test_asgi_disconnect_does_not_break_shadow() -> None:
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/x")
    async def x() -> dict:
        return {"ok": True}

    messages = _call(app, "/x", disconnect_after_body=True)
    assert next(m["status"] for m in messages if m["type"] == "http.response.start") == 200


def test_slow_streaming_response() -> None:
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/slow")
    async def slow():
        async def chunks():
            for index in range(2):
                time.sleep(0.01)
                yield f"{index}".encode()

        return StreamingResponse(chunks(), media_type="text/plain")

    messages = _call(app, "/slow")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    assert body == b"01"


def test_clock_skew_and_lease_expiry(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w", lease_seconds=60, now=T0)
    assert store.recover_stale_running(now=T0 - timedelta(hours=1)) == []
    assert store.recover_stale_running(now=T0 + timedelta(days=1)) != []


def test_ledger_append_interruption(tmp_path: Path) -> None:
    ledger = al.ArtifactLedger(tmp_path / "l.db", create=True)
    process = subprocess.Popen(
        [PYTHON, str(ROOT / "scripts/m677_ledger_worker.py"), "--db", str(ledger.path), "--mode", "append-uncommitted"],
        cwd=ROOT,
        env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "backend")},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        import json

        line = process.stdout.readline()
        assert json.loads(line)["uncommitted"] is True
        process.kill()
        process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
    assert ledger.entries() == []


def test_unknown_registry_status_rejected() -> None:
    with pytest.raises(sr.UnknownStatus):
        sr.describe("CHAOS_UNKNOWN")


def test_partial_artifact_write_leaves_no_sidecar(tmp_path: Path, monkeypatch) -> None:
    manifest = am.build_manifest(
        artifact_id="a",
        artifact_type="backtest",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="PASS",
        unknown_reasons={name: "synthetic" for name in ("data_revision", "db_identity", "price_domain", "as_of_date", "known_at", "universe_revision", "coverage_window")},
    )

    def fail(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(am, "_atomic_write", fail)
    path = tmp_path / "artifact.json"
    with pytest.raises(OSError):
        am.write_artifact(path, {"v": 1}, manifest)
    assert not path.exists()
    assert not (tmp_path / "artifact.json.manifest.json").exists()


def _call(app, path: str, *, disconnect_after_body: bool = False) -> list[dict]:
    messages: list[dict] = []
    sent = False
    never = asyncio.Event()

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        if disconnect_after_body:
            return {"type": "http.disconnect"}
        await never.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
        "root_path": "",
    }
    asyncio.run(app(scope, receive, send))
    return messages
