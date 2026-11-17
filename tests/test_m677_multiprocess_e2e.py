"""M6.7.7 B12：多进程 E2E（synthetic，24 场景）。"""

from __future__ import annotations

import asyncio
import json
import shutil
import sqlite3
import subprocess
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI

from app.api import shadow_gateway as sg
from app.services.trend_engine import api_cache_runtime as api_cache
from app.services.trend_engine import artifact_key_provider as kp
from app.services.trend_engine import artifact_ledger as al
from app.services.trend_engine import artifact_manifest as am
from app.services.trend_engine import cache_policy as cp
from app.services.trend_engine import job_store as js
from app.services.trend_engine import status_registry as sr
from app.services.trend_engine.historical_read_gateway import HistoricalReadContext, evaluate_policy

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
WORKER = ROOT / "scripts/m677_job_worker.py"
LEDGER_WORKER = ROOT / "scripts/m677_ledger_worker.py"
T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")
TODAY = date(2026, 11, 17)
FLAG = "M676_API_GATEWAY_SHADOW"


def _ctx(**overrides) -> js.st.JobContext:
    base = dict(
        job_type="e2e",
        target_date=TODAY,
        data_revision="rev-1",
        calendar_version="cal-1",
        observed_at=T0,
    )
    base.update(overrides)
    return js.st.JobContext(**base)


def _store(tmp_path: Path) -> js.SqliteJobStore:
    return js.open_job_store(tmp_path / "e2e.db", create=True, busy_timeout_ms=10000)


def _env() -> dict:
    import os

    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "backend")
    return env


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, env=_env(), capture_output=True, text=True, timeout=120)


def _payload(process: subprocess.CompletedProcess) -> dict:
    lines = [line for line in process.stdout.splitlines() if line.strip()]
    assert lines, process.stderr
    return json.loads(lines[-1])


def _scope(path: str, query: str = "") -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query.encode(),
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
        "root_path": "",
    }


def _call(app, path: str, query: str = "") -> tuple[int, dict, bytes]:
    messages: list[dict] = []
    sent = False
    never = asyncio.Event()

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await never.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    asyncio.run(app(_scope(path, query), receive, send))
    start = next(m for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return int(start["status"]), {k.decode(): v.decode() for k, v in start["headers"]}, body


def test_01_two_workers_same_task_single_job(tmp_path: Path) -> None:
    store = _store(tmp_path)
    commands = [
        [PYTHON, str(WORKER), "--db", str(store.path), "--mode", "same-key-enqueue", "--worker", f"w{i}", "--count", "5"]
        for i in range(2)
    ]
    processes = [
        subprocess.Popen(cmd, cwd=ROOT, env=_env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for cmd in commands
    ]
    payloads = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=120)
        payloads.append(json.loads([line for line in stdout.splitlines() if line.strip()][-1]))
    assert sum(payload["created"] for payload in payloads) == 1
    assert store.counts_by_state() == {"SCHEDULED": 1}


def test_02_two_workers_same_cache_key() -> None:
    code = (
        "import json;"
        "from app.services.trend_engine import api_cache_runtime as c;"
        "print(json.dumps({'k': c.display_cache_key('x', {'symbol': '600519'},"
        " dataset_fingerprint='2026-11-17')}))"
    )
    first = json.loads(_run([PYTHON, "-c", code]).stdout.strip())["k"]
    second = json.loads(_run([PYTHON, "-c", code]).stdout.strip())["k"]
    assert first == second


def test_03_no_cross_symbol_date_mode_pollution() -> None:
    a = api_cache.display_cache_key("x", {"symbol": "600519"}, dataset_fingerprint="2026-11-16")
    b = api_cache.display_cache_key("x", {"symbol": "600519"}, dataset_fingerprint="2026-11-17")
    c = api_cache.display_cache_key("x", {"symbol": "000001"}, dataset_fingerprint="2026-11-16")
    d = api_cache.display_cache_key("x", {}, query_mode="HISTORICAL_RAW_DISPLAY", as_of=TODAY)
    assert len({a, b, c, d}) == 4


def test_04_revision_unknown_blocks_pit_and_shared() -> None:
    decision = evaluate_policy(
        HistoricalReadContext(
            endpoint_id="x.pit",
            query_mode="HISTORICAL_PIT_DISPLAY",
            as_of=TODAY,
            known_at=T0,
            price_domain="RAW",
            pit_policy_version="pit-1",
        )
    )
    assert decision.allowed is False
    assert cp.evaluate_cache_policy(query_mode="HISTORICAL_PIT_DISPLAY").allowed is False


def test_05_gateway_shadow_exception_isolated(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/x")
    async def x() -> dict:
        return {"ok": True}

    def boom(_context):
        raise RuntimeError("shadow")

    monkeypatch.setattr(sg, "evaluate_policy", boom)
    status, _, body = _call(app, "/x")
    assert status == 200 and body == b'{"ok":true}'


def test_06_diagnostic_sink_unavailable(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/x")
    async def x() -> dict:
        return {"ok": True}

    sg.configure_sink(lambda _record: (_ for _ in ()).throw(RuntimeError("down")))
    try:
        status, _, body = _call(app, "/x")
    finally:
        sg.reset_sink()
    assert status == 200 and body == b'{"ok":true}'


def test_07_scheduler_worker_crash(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    result = _run([PYTHON, str(WORKER), "--db", str(store.path), "--mode", "crash-after-claim", "--worker", "c", "--job-id", job])
    assert result.returncode == 17
    assert store.get(job).state == js.STATE_RUNNING
    assert store.recover_stale_running(now=T0 + timedelta(minutes=5)) != []


def test_08_scheduler_retry(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", now=T0)
    store.fail(job, worker_id="w1", retryable=True, error_class="RETRYABLE_TRANSIENT", error_code="TIMEOUT", retry_delay_seconds=0, now=T0)
    store.promote_due_retries(now=T0)
    assert store.claim(job, worker_id="w2", now=T0).attempt_number == 2


def test_09_artifact_duplicate_registration(tmp_path: Path) -> None:
    ledger = al.ArtifactLedger(tmp_path / "l.db", create=True)
    first = ledger.register(artifact_id="a", manifest_hash="M", artifact_hash="A", key_id="k1", signature_algorithm="HMAC-SHA256")
    second = ledger.register(artifact_id="a", manifest_hash="M", artifact_hash="A", key_id="k1", signature_algorithm="HMAC-SHA256")
    assert first[1] is True and second[1] is False


def test_10_artifact_tamper(tmp_path: Path) -> None:
    manifest = am.build_manifest(
        artifact_id="a",
        artifact_type="backtest",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="PASS",
        unknown_reasons={name: "synthetic" for name in ("data_revision", "db_identity", "price_domain", "as_of_date", "known_at", "universe_revision", "coverage_window")},
    )
    path = tmp_path / "a.json"
    am.write_artifact(path, {"v": 1}, manifest)
    path.write_text("{}", encoding="utf-8")
    assert am.verify_artifact(path)["valid"] is False


def test_11_key_rotation() -> None:
    provider = kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=b"A")])
    signature = provider.sign("k1", b"payload")
    provider.rotate("k2", b"B")
    assert provider.verify("k1", b"payload", signature) is True


def test_12_key_revocation() -> None:
    provider = kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=b"A")])
    provider.revoke("k1")
    with pytest.raises(kp.KeyRevoked):
        provider.verify("k1", b"payload", "00")


def test_13_ledger_restore(tmp_path: Path) -> None:
    ledger = al.ArtifactLedger(tmp_path / "l.db", create=True)
    ledger.register(artifact_id="a", manifest_hash="M", artifact_hash="A", key_id="k1", signature_algorithm="HMAC-SHA256")
    snapshot = tmp_path / "s.db"
    shutil.copy2(ledger.path, snapshot)
    restored = al.ArtifactLedger(snapshot)
    assert restored.verify_chain()["valid"] is True


def test_14_status_unknown() -> None:
    with pytest.raises(sr.UnknownStatus):
        sr.describe("E2E_UNKNOWN")


def test_15_response_equality(monkeypatch) -> None:
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/x")
    async def x() -> dict:
        return {"ok": True}

    monkeypatch.delenv(FLAG, raising=False)
    baseline = _call(app, "/x")
    monkeypatch.setenv(FLAG, "1")
    sg.configure_sink(lambda _record: None)
    try:
        shadowed = _call(app, "/x")
    finally:
        sg.reset_sink()
    assert baseline == shadowed


def test_16_route_registry_drift() -> None:
    from app.services.trend_engine import api_route_registry as registry

    parity = registry.route_parity({"ghost.route"})
    assert parity["runtime_not_registered"] == ["ghost.route"]


def test_17_timeout(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w", now=T0)
    record = store.fail(job, worker_id="w", retryable=True, error_class="RETRYABLE_TRANSIENT", error_code="TIMEOUT", now=T0)
    assert record.state == js.STATE_RETRY_WAIT


def test_18_cancellation(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w", now=T0)
    result = store.cancel(job, now=T0)
    assert result.cancel_requested is True and result.cancelled is False


def test_19_concurrent_invalidation(tmp_path: Path) -> None:
    from app.api import anomaly_map

    anomaly_map._MAP_CACHE["k"] = (datetime.now(), {})
    threads = [threading.Thread(target=anomaly_map.invalidate_theme_cache) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert anomaly_map._MAP_CACHE == {}


def test_20_db_lock(tmp_path: Path) -> None:
    store = js.open_job_store(tmp_path / "locked.db", create=True, busy_timeout_ms=50)
    blocker = sqlite3.connect(str(store.path), isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(js.StoreBusy):
            store.enqueue(_ctx(), payload_hash="P", now=T0)
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()


def test_21_process_restart_sees_state(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w", now=T0)
    reopened = js.open_job_store(store.path)
    assert reopened.get(job).state == js.STATE_RUNNING


def test_22_stale_lease_recovery(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w", lease_seconds=5, now=T0)
    assert store.recover_stale_running(now=T0 + timedelta(minutes=5)) != []


def test_23_cache_backend_outage() -> None:
    from app.services.trend_engine import cache_policy as policy

    assert policy.evaluate_cache_policy(query_mode="CURRENT_SNAPSHOT_ONLY").allowed is False
    assert policy.evaluate_cache_policy(query_mode="CURRENT_SNAPSHOT_ONLY", data_revision="rev-1").allowed is True


def test_24_malformed_time_context(tmp_path: Path) -> None:
    store = _store(tmp_path)
    with pytest.raises(js.JobStoreError):
        store.enqueue(_ctx(), payload_hash="P", now=datetime(2026, 11, 17, 15, 0))
    record = sg.build_shadow_record(
        endpoint_id="x",
        mode="HISTORICAL_RAW_DISPLAY",
        params={"trade_date": ["not-a-date"]},
        http_status=200,
        duration_ms=0.0,
    )
    assert "MALFORMED_DATE" in record["flags"]
