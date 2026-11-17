"""M6.7.6 B12：全链路 synthetic E2E（24 场景，无真实数据/供应商）。

链路：API request → shadow context → Gateway → cache identity → 数据 fixture →
diagnostic_id → typed result → scheduler → artifact manifest → HMAC → ledger。
"""

from __future__ import annotations

import asyncio
import io
import json
import sqlite3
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
from app.services.trend_engine import cli_contract as cc
from app.services.trend_engine import job_store as js
from app.services.trend_engine import status_registry as sr
from app.services.trend_engine.historical_read_gateway import HistoricalReadContext, evaluate_policy

T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")
TODAY = date(2026, 11, 17)
FLAG = "M676_API_GATEWAY_SHADOW"


def _shadow(endpoint_id: str, mode: str, params: dict | None = None, status: int = 200) -> dict:
    return sg.build_shadow_record(
        endpoint_id=endpoint_id,
        mode=mode,
        params=params or {},
        http_status=status,
        duration_ms=0.1,
    )


def _context(**overrides) -> js.st.JobContext:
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
    return js.open_job_store(tmp_path / "e2e-jobs.db", create=True, busy_timeout_ms=5000)


def _call(app, path: str, query: str = "") -> tuple[int, dict, bytes]:
    scope = {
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
    messages: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    start = next(m for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return int(start["status"]), {k.decode(): v.decode() for k, v in start["headers"]}, body


def _synthetic_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/api/e2e/history")
    async def history(trade_date: str | None = None) -> dict:
        return {"rows": [{"close": 10.0}], "trade_date": trade_date}

    return app


def _synthetic_manifest(artifact_id: str) -> am.ArtifactManifest:
    reasons = {
        name: "synthetic fixture：未接真实数据版本"
        for name in (
            "data_revision",
            "db_identity",
            "price_domain",
            "as_of_date",
            "known_at",
            "universe_revision",
            "coverage_window",
        )
    }
    return am.build_manifest(
        artifact_id=artifact_id,
        artifact_type="backtest",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="PASS",
        unknown_reasons=reasons,
    )


# 1 RAW historical API
def test_01_raw_historical_api_is_allowed_but_not_pit() -> None:
    record = _shadow("market.overview", "HISTORICAL_RAW_DISPLAY", {"trade_date": ["2026-11-16"]})
    assert record["status"] == "ALLOWED"
    assert record["pit_verified"] is False
    assert record["formal_report_allowed"] is False


# 2 CURRENT snapshot API
def test_02_current_snapshot_api() -> None:
    record = _shadow("admin.status", "CURRENT_SNAPSHOT_ONLY")
    assert record["status"] == "ALLOWED"
    assert record["as_of"] is None


# 3 PIT missing revision
def test_03_pit_missing_revision_blocked() -> None:
    decision = evaluate_policy(
        HistoricalReadContext(
            endpoint_id="x.pit",
            query_mode="HISTORICAL_PIT_DISPLAY",
            as_of=TODAY,
            known_at=datetime.fromisoformat("2026-11-17T15:00:00+08:00"),
            price_domain="RAW",
            pit_policy_version="pit-1",
        )
    )
    assert decision.allowed is False
    assert "DATA_REVISION_REQUIRED" in decision.reasons


# 4 PIT missing known_at
def test_04_pit_missing_known_at_blocked() -> None:
    decision = evaluate_policy(
        HistoricalReadContext(
            endpoint_id="x.pit",
            query_mode="HISTORICAL_PIT_DISPLAY",
            as_of=TODAY,
            data_revision="rev-1",
            price_domain="RAW",
            pit_policy_version="pit-1",
        )
    )
    assert decision.allowed is False
    assert "KNOWN_AT_REQUIRED" in decision.reasons


# 5 cache hit
def test_05_cache_hit() -> None:
    key = api_cache.display_cache_key("e2e.cache", {"symbol": "600519"})
    entry = api_cache.wrap_cache_value(key, {"rows": 1}, query_mode="CURRENT_SNAPSHOT_ONLY")
    valid, value = api_cache.unwrap_cache_value(entry, key=key, query_mode="CURRENT_SNAPSHOT_ONLY")
    assert valid is True and value == {"rows": 1}


# 6 cache miss
def test_06_cache_miss() -> None:
    key = api_cache.display_cache_key("e2e.cache", {"symbol": "600519"})
    other = api_cache.display_cache_key("e2e.cache", {"symbol": "000001"})
    entry = api_cache.wrap_cache_value(key, {"rows": 1}, query_mode="CURRENT_SNAPSHOT_ONLY")
    assert api_cache.unwrap_cache_value(entry, key=other, query_mode="CURRENT_SNAPSHOT_ONLY") == (False, None)


# 7 revision change
def test_07_revision_change_changes_namespace() -> None:
    one = api_cache.display_cache_key(
        "e2e.hist", {}, query_mode="HISTORICAL_RAW_DISPLAY", as_of=TODAY, data_revision="rev-1"
    )
    two = api_cache.display_cache_key(
        "e2e.hist", {}, query_mode="HISTORICAL_RAW_DISPLAY", as_of=TODAY, data_revision="rev-2"
    )
    assert one != two


# 8 cache invalidation
def test_08_cache_invalidation() -> None:
    from app.api import admin as admin_api

    admin_api._coverage_cache = (datetime.now(), {"schema": "legacy"})
    admin_api._invalidate_coverage_cache()
    assert admin_api._coverage_cache is None


# 9 scheduler retry
def test_09_scheduler_retry_preserves_context(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_context(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", now=T0)
    store.fail(
        job,
        worker_id="w1",
        retryable=True,
        error_class="RETRYABLE_TRANSIENT",
        error_code="TIMEOUT",
        retry_delay_seconds=0,
        now=T0,
    )
    store.promote_due_retries(now=T0)
    record = store.claim(job, worker_id="w2", now=T0)
    assert record.attempt_number == 2
    assert record.data_revision == "rev-1"
    assert record.calendar_version == "cal-1"


# 10 worker crash
def test_10_worker_crash_recovery(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_context(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", lease_seconds=5, now=T0)
    recovered = store.recover_stale_running(now=T0 + timedelta(minutes=5))
    assert [item.job_id for item in recovered] == [job]
    assert store.get(job).state == js.STATE_RETRY_WAIT


# 11 duplicate enqueue
def test_11_duplicate_enqueue_single_job(tmp_path: Path) -> None:
    store = _store(tmp_path)
    first = store.enqueue(_context(), payload_hash="P", now=T0)
    second = store.enqueue(_context(), payload_hash="P", now=T0)
    assert first.job_id == second.job_id
    assert second.created is False
    assert store.counts_by_state() == {"SCHEDULED": 1}


# 12 CLI exit code
def test_12_cli_typed_exit_codes() -> None:
    assert cc.run_cli(lambda _argv: cc.result_from_status("PASS")) == 0
    assert cc.run_cli(lambda _argv: cc.result_from_status("NOT_BACKTEST_ELIGIBLE")) == 4
    assert cc.run_cli(lambda _argv: cc.result_from_status("DATA_QUALITY_INVALID")) == 6


# 13 artifact tamper
def test_13_artifact_tamper_detected(tmp_path: Path) -> None:
    manifest = _synthetic_manifest("art-e2e")
    path = tmp_path / "artifact.json"
    am.write_artifact(path, {"value": 1}, manifest)
    path.write_text(json.dumps({"value": 2}), encoding="utf-8")
    verdict = am.verify_artifact(path)
    assert verdict["valid"] is False
    assert "ARTIFACT_CONTENT_MISMATCH" in verdict["flags"]


# 14 artifact replay
def test_14_artifact_replay_detected(tmp_path: Path) -> None:
    ledger = al.ArtifactLedger(tmp_path / "ledger.db", create=True)
    ledger.register(
        artifact_id="art-e2e",
        manifest_hash="M",
        artifact_hash="A",
        key_id="k1",
        signature_algorithm="HMAC-SHA256",
        now=T0,
    )
    verdict = ledger.verify(artifact_id="art-e2e", manifest_hash="M", artifact_hash="A")
    assert verdict["replay"] is True
    assert verdict["reason"] == "ALREADY_ACCEPTED"


# 15 key rotation
def test_15_key_rotation_keeps_old_verifiable() -> None:
    provider = kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=b"synthetic-A")])
    signature = provider.sign("k1", b"payload", at=T0)
    provider.rotate("k2", b"synthetic-B", not_before=T0)
    assert provider.verify("k1", b"payload", signature, at=T0) is True
    assert provider.active_key(at=T0).key_id == "k2"


# 16 key revocation
def test_16_key_revocation_rejected() -> None:
    provider = kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=b"synthetic-A")])
    provider.revoke("k1")
    with pytest.raises(kp.KeyRevoked):
        provider.verify("k1", b"payload", "00", at=T0)


# 17 ledger unavailable
def test_17_ledger_unavailable(tmp_path: Path) -> None:
    with pytest.raises(al.LedgerUnavailable):
        al.ArtifactLedger(tmp_path / "missing.db")


# 18 status unknown
def test_18_unknown_status_fails_closed() -> None:
    with pytest.raises(sr.UnknownStatus):
        sr.describe("E2E_UNKNOWN")
    assert sr.merge_statuses([]) == "UNKNOWN"


# 19 timeout
def test_19_timeout_goes_retry_wait(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_context(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", now=T0)
    record = store.fail(
        job,
        worker_id="w1",
        retryable=True,
        error_class="RETRYABLE_TRANSIENT",
        error_code="TIMEOUT",
        now=T0,
    )
    assert record.state == js.STATE_RETRY_WAIT
    assert record.last_error_code == "TIMEOUT"


# 20 cancellation
def test_20_cancellation(tmp_path: Path) -> None:
    store = _store(tmp_path)
    scheduled = store.enqueue(_context(params={"k": "s"}), payload_hash="P1", now=T0).job_id
    running = store.enqueue(_context(params={"k": "r"}), payload_hash="P2", now=T0).job_id
    store.claim(running, worker_id="w1", now=T0)
    assert store.cancel(scheduled, now=T0).cancelled is True
    result = store.cancel(running, now=T0)
    assert result.cancel_requested is True
    assert result.cancelled is False


# 21 concurrent request
def test_21_concurrent_shadow_requests_consistent() -> None:
    diagnostics: list[str] = []
    lock = threading.Lock()

    def worker() -> None:
        record = _shadow("main.health", "CURRENT_SNAPSHOT_ONLY")
        with lock:
            diagnostics.append(record["diagnostic_id"])

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(set(diagnostics)) == 1


# 22 database lock
def test_22_database_lock_is_explicit(tmp_path: Path) -> None:
    store = js.open_job_store(tmp_path / "locked.db", create=True, busy_timeout_ms=50)
    blocker = sqlite3.connect(str(store.path), isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(js.StoreBusy):
            store.enqueue(_context(), payload_hash="P", now=T0)
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()


# 23 diagnostic sink failure
def test_23_diagnostic_sink_failure_isolated(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    records: list[dict] = []
    sg.configure_sink(lambda record: (_ for _ in ()).throw(RuntimeError("sink down")))
    try:
        status, _, body = _call(_synthetic_app(), "/api/e2e/history", "trade_date=2026-11-16")
    finally:
        sg.configure_sink(records.append)
        sg.reset_sink()
    assert status == 200
    assert json.loads(body)["trade_date"] == "2026-11-16"


# 24 response equality
def test_24_response_equality(monkeypatch) -> None:
    app = _synthetic_app()
    monkeypatch.delenv(FLAG, raising=False)
    baseline = _call(app, "/api/e2e/history", "trade_date=2026-11-16")
    monkeypatch.setenv(FLAG, "1")
    sink: list[dict] = []
    sg.configure_sink(sink.append)
    try:
        shadowed = _call(app, "/api/e2e/history", "trade_date=2026-11-16")
    finally:
        sg.reset_sink()
    assert baseline == shadowed
    assert sink and sink[0]["response_changed"] is False


# 附加：完整链路（shadow → cache → typed → artifact → HMAC → ledger）
def test_full_chain_synthetic(tmp_path: Path) -> None:
    record = _shadow("market.overview", "HISTORICAL_RAW_DISPLAY", {"trade_date": ["2026-11-16"]})
    key = api_cache.display_cache_key(
        "market.overview",
        {"trade_date": "2026-11-16"},
        query_mode="HISTORICAL_RAW_DISPLAY",
        as_of=TODAY,
    )
    cache_entry = api_cache.wrap_cache_value(
        key, {"rows": [{"close": 10.0}]}, query_mode="HISTORICAL_RAW_DISPLAY"
    )
    valid, value = api_cache.unwrap_cache_value(
        cache_entry, key=key, query_mode="HISTORICAL_RAW_DISPLAY"
    )
    assert valid and value["rows"][0]["close"] == 10.0

    provider = kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=b"synthetic-key")])
    manifest = _synthetic_manifest("art-chain")
    path = tmp_path / "chain.json"
    am.write_artifact(path, {"records": value["rows"]}, manifest, signing_key=provider.resolve("k1").secret, key_id="k1")
    sidecar = json.loads((tmp_path / "chain.json.manifest.json").read_text(encoding="utf-8"))
    assert sidecar["key_id"] == "k1"
    verdict = am.verify_artifact(path, signing_key=provider.resolve("k1").secret, expected_key_id="k1")
    assert verdict["valid"] is True

    ledger = al.ArtifactLedger(tmp_path / "chain-ledger.db", create=True)
    entry, created = ledger.register(
        artifact_id="art-chain",
        manifest_hash=am.manifest_hash(manifest),
        artifact_hash=sidecar["artifact_hash"],
        key_id="k1",
        signature_algorithm="HMAC-SHA256",
        now=T0,
    )
    assert created is True
    assert ledger.verify(
        artifact_id="art-chain",
        manifest_hash=am.manifest_hash(manifest),
        artifact_hash=sidecar["artifact_hash"],
    )["accepted"] is True
    assert entry.sequence == 1

    result = cc.result_from_status("PASS", payload={"diagnostic_id": record["diagnostic_id"]})
    assert result.exit_code == 0
    out = io.StringIO()
    cc.emit(result, stdout=out, stderr=io.StringIO())
    assert json.loads(out.getvalue())["payload"]["diagnostic_id"].startswith("diag-")
