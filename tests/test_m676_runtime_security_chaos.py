"""M6.7.6 B13：安全、并发、恢复与兼容性专项。"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app.api import shadow_gateway as sg
from app.services.trend_engine import api_cache_runtime as api_cache
from app.services.trend_engine import artifact_key_provider as kp
from app.services.trend_engine import artifact_ledger as al
from app.services.trend_engine import artifact_manifest as am
from app.services.trend_engine import cli_contract as cc
from app.services.trend_engine import job_store as js
from app.services.trend_engine import status_registry as sr
from app.services.trend_engine.historical_api_cache import CacheIdentityError

T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")
TODAY = date(2026, 11, 17)


def _ctx(**overrides) -> js.st.JobContext:
    base = dict(
        job_type="chaos",
        target_date=TODAY,
        data_revision="rev-1",
        calendar_version="cal-1",
        observed_at=T0,
    )
    base.update(overrides)
    return js.st.JobContext(**base)


def _store(tmp_path: Path) -> js.SqliteJobStore:
    return js.open_job_store(tmp_path / "chaos.db", create=True, busy_timeout_ms=5000)


def _manifest(artifact_id: str) -> am.ArtifactManifest:
    reasons = {
        name: "synthetic chaos fixture"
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


# ---------------------------------------------------------------- API / cache


def test_cache_key_collision_impossible_for_distinct_inputs() -> None:
    keys = {
        api_cache.display_cache_key("x", {"symbol": "600519", "i": index})
        for index in range(200)
    }
    assert len(keys) == 200


def test_cross_date_and_cross_symbol_isolation() -> None:
    a = api_cache.display_cache_key("x", {"symbol": "600519"}, dataset_fingerprint="2026-11-16")
    b = api_cache.display_cache_key("x", {"symbol": "600519"}, dataset_fingerprint="2026-11-17")
    c = api_cache.display_cache_key("x", {"symbol": "000001"}, dataset_fingerprint="2026-11-16")
    assert len({a, b, c}) == 3


def test_revision_downgrade_does_not_reuse_newer_cache() -> None:
    newer = api_cache.display_cache_key(
        "x", {}, query_mode="HISTORICAL_RAW_DISPLAY", as_of=TODAY, data_revision="rev-2"
    )
    older = api_cache.display_cache_key(
        "x", {}, query_mode="HISTORICAL_RAW_DISPLAY", as_of=TODAY, data_revision="rev-1"
    )
    assert newer != older
    entry = api_cache.wrap_cache_value(newer, "newer", query_mode="HISTORICAL_RAW_DISPLAY")
    assert api_cache.unwrap_cache_value(
        entry, key=older, query_mode="HISTORICAL_RAW_DISPLAY"
    ) == (False, None)


def test_empty_timezone_is_rejected() -> None:
    with pytest.raises(CacheIdentityError):
        api_cache.display_cache_key("x", {}, timezone_name="")


def test_large_date_range_does_not_grow_key() -> None:
    key = api_cache.display_cache_key(
        "x",
        {"start": "1990-01-01", "end": "2026-11-17", "days": 13000},
        query_mode="HISTORICAL_RAW_DISPLAY",
        as_of=date(1990, 1, 1),
    )
    assert len(key.split(":", 1)[1]) == 64


def test_unknown_endpoint_is_fail_closed() -> None:
    record = sg.build_shadow_record(
        endpoint_id="ghost.endpoint",
        mode=sg.QueryMode.UNKNOWN_UNVERIFIED.value,
        params={},
        http_status=200,
        duration_ms=0.0,
    )
    assert record["status"] == "UNKNOWN_UNVERIFIED"
    assert record["allowed"] is False


def test_diagnostic_record_schema_does_not_drift() -> None:
    record = sg.build_shadow_record(
        endpoint_id="admin.status",
        mode="CURRENT_SNAPSHOT_ONLY",
        params={},
        http_status=200,
        duration_ms=0.0,
    )
    assert set(record) == {
        "endpoint_id",
        "mode",
        "status",
        "allowed",
        "formal_report_allowed",
        "pit_verified",
        "diagnostics",
        "reasons",
        "shadow",
        "response_changed",
        "http_status",
        "duration_ms",
        "historical_param_present",
        "as_of",
        "flags",
        "diagnostic_id",
    }


def test_diagnostic_injection_values_are_not_echoed() -> None:
    payload = 'X\n{"injected":1}'
    record = sg.build_shadow_record(
        endpoint_id="admin.status",
        mode="CURRENT_SNAPSHOT_ONLY",
        params={"trade_date": [payload]},
        http_status=200,
        duration_ms=0.0,
    )
    assert payload not in json.dumps(record, ensure_ascii=False)
    assert "MALFORMED_DATE" in record["flags"]


# ---------------------------------------------------------------- Scheduler


def test_concurrent_stale_recovery_and_claim_single_winner(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="dead", lease_seconds=5, now=T0)
    later = T0 + timedelta(minutes=5)
    errors: list[str] = []
    lock = threading.Lock()

    def worker(name: str) -> None:
        try:
            store.recover_stale_running(now=later)
            store.promote_due_retries(now=later)
            store.claim(job, worker_id=name, now=later)
        except js.JobStoreError as exc:
            with lock:
                errors.append(type(exc).__name__)

    threads = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    record = store.get(job)
    assert record.state == js.STATE_RUNNING
    assert record.lease_owner in {"w0", "w1", "w2"}
    assert len(errors) == 2


def test_cancellation_and_success_race_has_single_terminal(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", now=T0)
    barrier = threading.Barrier(2)

    def canceller() -> None:
        barrier.wait()
        store.cancel(job, now=T0)

    def finisher() -> None:
        barrier.wait()
        store.succeed(job, worker_id="w1", now=T0)

    threads = [threading.Thread(target=canceller), threading.Thread(target=finisher)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    record = store.get(job)
    assert record.state in {js.STATE_SUCCEEDED, js.STATE_CANCELLED}
    # 成功优先：cancel 只置请求位
    assert record.state == js.STATE_SUCCEEDED


def test_idempotency_collision_across_job_types(tmp_path: Path) -> None:
    store = _store(tmp_path)
    a = store.enqueue(_ctx(job_type="scan_patterns"), payload_hash="P", now=T0)
    b = store.enqueue(_ctx(job_type="scan_rps"), payload_hash="P", now=T0)
    assert a.job_id != b.job_id


def test_clock_skew_earlier_than_lease_does_not_recover(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    store.claim(job, worker_id="w1", lease_seconds=600, now=T0)
    assert store.recover_stale_running(now=T0 - timedelta(hours=1)) == []


def test_stale_context_preserved_after_recovery(tmp_path: Path) -> None:
    store = _store(tmp_path)
    job = store.enqueue(_ctx(), payload_hash="P", now=T0).job_id
    before = store.get(job).original_context_json
    store.claim(job, worker_id="w1", lease_seconds=5, now=T0)
    store.recover_stale_running(now=T0 + timedelta(minutes=5))
    assert store.get(job).original_context_json == before


# ---------------------------------------------------------------- Artifact


def test_key_spoofing_does_not_verify() -> None:
    provider = kp.InMemoryKeyProvider(
        [
            kp.KeyRecord(key_id="k1", secret=b"synthetic-A"),
            kp.KeyRecord(key_id="k2", secret=b"synthetic-B"),
        ]
    )
    signature = provider.sign("k1", b"payload", at=T0)
    # 用 k2 的密钥无法伪造 k1 的签名：显式用 k2 的秘密计算
    import hashlib
    import hmac

    forged = hmac.new(b"synthetic-B", b"payload", hashlib.sha256).hexdigest().upper()
    assert provider.verify("k1", b"payload", forged, at=T0) is False
    assert provider.verify("k1", b"payload", signature, at=T0) is True


def test_rotation_race_keeps_old_signature_valid() -> None:
    provider = kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=b"synthetic-A")])
    signature = provider.sign("k1", b"payload", at=T0)
    results: list[bool] = []
    lock = threading.Lock()

    def rotator() -> None:
        provider.rotate("k2", b"synthetic-B", not_before=T0)

    def verifier() -> None:
        value = provider.verify("k1", b"payload", signature, at=T0)
        with lock:
            results.append(value)

    threads = [threading.Thread(target=rotator), threading.Thread(target=verifier)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == [True]


def test_manifest_tamper_and_replacement(tmp_path: Path) -> None:
    manifest = _manifest("art-1")
    path = tmp_path / "a.json"
    am.write_artifact(path, {"v": 1}, manifest)
    other = tmp_path / "b.json"
    am.write_artifact(other, {"v": 2}, _manifest("art-2"))
    path.write_text(other.read_text(encoding="utf-8"), encoding="utf-8")
    verdict = am.verify_artifact(path)
    assert verdict["valid"] is False
    assert "ARTIFACT_CONTENT_MISMATCH" in verdict["flags"]


def test_partial_write_missing_sidecar(tmp_path: Path) -> None:
    manifest = _manifest("art-3")
    path = tmp_path / "c.json"
    am.write_artifact(path, {"v": 3}, manifest)
    path.with_name(path.name + ".manifest.json").unlink()
    verdict = am.verify_artifact(path)
    assert verdict["valid"] is False
    assert "SIDECAR_MISSING" in verdict["flags"]


def test_path_traversal_rejected(tmp_path: Path) -> None:
    with pytest.raises(am.ManifestError):
        am.write_artifact(tmp_path / ".." / "escape.json", {"v": 1}, _manifest("art-4"))


def test_concurrent_writers_same_path(tmp_path: Path) -> None:
    path = tmp_path / "shared.json"
    errors: list[BaseException] = []

    def worker(value: int) -> None:
        try:
            am.write_artifact(path, {"v": value}, _manifest(f"art-{value}"))
        except BaseException as exc:  # noqa: BLE001 - 测试收集
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(index,)) for index in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert am.verify_artifact(path)["valid"] is True


def test_symlink_rejected_when_supported(tmp_path: Path) -> None:
    target = tmp_path / "real.json"
    target.write_text("{}", encoding="utf-8")
    link = tmp_path / "link.json"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("当前环境不允许创建 symlink")
    with pytest.raises(am.ManifestError):
        am.write_artifact(link, {"v": 1}, _manifest("art-5"))


def test_ledger_rollback_and_corruption(tmp_path: Path) -> None:
    ledger = al.ArtifactLedger(tmp_path / "l.db", create=True)
    ledger.register(
        artifact_id="a1",
        manifest_hash="M",
        artifact_hash="A",
        key_id="k1",
        signature_algorithm="HMAC-SHA256",
        now=T0,
    )
    connection = sqlite3.connect(str(ledger.path))
    try:
        connection.execute("DROP TRIGGER ledger_no_delete")
        connection.execute("DELETE FROM ledger_entries")
        connection.commit()
    finally:
        connection.close()
    with pytest.raises(al.LedgerIntegrityError):
        al.ArtifactLedger(ledger.path)


# ---------------------------------------------------------------- CLI / Status


def test_unknown_status_and_wrong_exit_mapping() -> None:
    assert cc.result_from_status("NOT_A_STATUS").exit_code == 3
    assert cc.result_from_status("AUTHORIZATION_REQUIRED").exit_code == 5
    assert cc.result_from_status("PARAMETER_ERROR").exit_code == 2
    with pytest.raises(sr.UnknownStatus):
        sr.describe("NOT_A_STATUS")


def test_cli_exception_not_swallowed() -> None:
    import contextlib
    import io

    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = cc.run_cli(lambda _argv: (_ for _ in ()).throw(ValueError("bad")))
    assert code == 2
    assert "bad" in err.getvalue()


def test_nested_python_invocation_returns_int() -> None:
    inner = cc.run_cli(lambda _argv: cc.result_from_status("PASS"))
    outer = cc.run_cli(lambda _argv: inner)
    assert isinstance(inner, int)
    assert outer == 0


def test_stdout_stderr_contamination() -> None:
    import io

    out, err = io.StringIO(), io.StringIO()
    cc.emit(cc.result_from_status("PASS"), stdout=out, stderr=err)
    cc.emit(cc.result_from_status("DATA_QUALITY_INVALID"), stdout=out, stderr=err)
    assert json.loads(out.getvalue().splitlines()[0])["status"] == "PASS"
    assert json.loads(err.getvalue())["exit_code"] == 6


def test_all_feature_flags_default_off() -> None:
    from app.services.trend_engine import runtime_flags

    empty: dict[str, str] = {}
    assert runtime_flags.scheduler_persistence_enabled(empty) is False
    assert runtime_flags.api_gateway_shadow_enabled(empty) is False
    assert runtime_flags.api_cache_identity_enabled(empty) is False
    assert runtime_flags.scheduler_persistence_enabled({"M676_SCHEDULER_PERSISTENCE": "0"}) is False
    assert runtime_flags.api_gateway_shadow_enabled({"M676_API_GATEWAY_SHADOW": "false"}) is False
    assert runtime_flags.api_gateway_shadow_enabled({"M676_API_GATEWAY_SHADOW": "1"}) is True
