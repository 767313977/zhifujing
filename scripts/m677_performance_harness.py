"""M6.7.7 B8/B9：性能 harness v2（每个 session 独立进程）。

只测 synthetic fixture，不连接真实供应商/研究库。
单 session 输出 JSON；runner 由 `m677_performance_runner.py` 负责。

用法：
    python scripts/m677_performance_harness.py --session 1 --iterations 200
"""

from __future__ import annotations

import argparse
import io
import json
import os
import platform
import sqlite3
import statistics
import sys
import tempfile
import time
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.api import shadow_gateway as sg  # noqa: E402
from app.services.trend_engine import api_cache_runtime as api_cache  # noqa: E402
from app.services.trend_engine import artifact_key_provider as kp  # noqa: E402
from app.services.trend_engine import artifact_ledger as al  # noqa: E402
from app.services.trend_engine import cli_contract as cc  # noqa: E402
from app.services.trend_engine import job_store as js  # noqa: E402
from app.services.trend_engine import status_registry as sr  # noqa: E402
from app.services.trend_engine.api_endpoint_inventory import API_ENDPOINT_CLASSIFICATION  # noqa: E402

T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")


def _pct(values: list[float], ratio: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(ratio * (len(ordered) - 1)))))
    return ordered[index]


def _measure(fn, iterations: int, warmup: int = 20) -> list[float]:
    for _ in range(warmup):
        fn()
    samples: list[float] = []
    for _ in range(iterations):
        started = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - started) * 1000.0)
    return samples


def _summarize(name: str, samples: list[float]) -> dict:
    median = statistics.median(samples)
    mad = statistics.median([abs(value - median) for value in samples]) if samples else 0.0
    p95 = _pct(samples, 0.95)
    p99 = _pct(samples, 0.99)
    return {
        "benchmark": name,
        "samples": len(samples),
        "median_ms": round(median, 6),
        "p95_ms": round(p95, 6),
        "p99_ms": round(p99, 6),
        "mad_ms": round(mad, 6),
        "cv": round((mad / median) if median else 0.0, 4),
        "p95_over_p50": round((p95 / median) if median else 0.0, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", type=int, default=1)
    parser.add_argument("--iterations", type=int, default=200)
    args = parser.parse_args()

    temp = Path(tempfile.mkdtemp(prefix=f"m677-perf-s{args.session}-"))
    store = js.open_job_store(temp / "jobs.db", create=True, busy_timeout_ms=5000)
    ledger = al.ArtifactLedger(temp / "ledger.db", create=True)
    provider = kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=b"perf-synthetic")])
    counter = {"n": 0}
    endpoint_ids = sorted(API_ENDPOINT_CLASSIFICATION)

    def shadow() -> None:
        index = counter["n"] % len(endpoint_ids)
        counter["n"] += 1
        endpoint_id = endpoint_ids[index]
        sg.build_shadow_record(
            endpoint_id=endpoint_id,
            mode=API_ENDPOINT_CLASSIFICATION[endpoint_id],
            params={"trade_date": ["2026-11-16"]},
            http_status=200,
            duration_ms=0.0,
        )

    def identity() -> None:
        counter["n"] += 1
        api_cache.display_cache_key("perf", {"i": counter["n"] % 997}, dataset_fingerprint="2026-11-17")

    key = api_cache.display_cache_key("perf.hit", {"symbol": "600519"})
    entry = api_cache.wrap_cache_value(key, {"v": 1}, query_mode="CURRENT_SNAPSHOT_ONLY")
    other = api_cache.display_cache_key("perf.hit", {"symbol": "000001"})

    def cache_hit() -> None:
        api_cache.unwrap_cache_value(entry, key=key, query_mode="CURRENT_SNAPSHOT_ONLY")

    def cache_miss() -> None:
        api_cache.unwrap_cache_value(entry, key=other, query_mode="CURRENT_SNAPSHOT_ONLY")

    def scheduler_cycle() -> None:
        counter["n"] += 1
        context = js.st.JobContext(
            job_type="perf",
            target_date=date(2026, 11, 17),
            data_revision="rev-1",
            calendar_version="cal-1",
            observed_at=T0,
            params={"n": counter["n"]},
        )
        result = store.enqueue(context, payload_hash=f"P{counter['n']}", now=T0)
        store.claim(result.job_id, worker_id="w1", now=T0)
        store.succeed(result.job_id, worker_id="w1", now=T0)

    for index in range(50):
        store.enqueue(
            js.st.JobContext(
                job_type="recovery",
                target_date=date(2026, 11, 17),
                data_revision="rev-1",
                calendar_version="cal-1",
                observed_at=T0,
                params={"i": index},
            ),
            payload_hash=f"R{index}",
            now=T0,
        )

    def recovery() -> None:
        store.recover_stale_running(now=T0)

    def ledger_register() -> None:
        counter["n"] += 1
        ledger.register(
            artifact_id=f"perf-{counter['n']}",
            manifest_hash="M",
            artifact_hash=f"A{counter['n']}",
            key_id="k1",
            signature_algorithm="HMAC-SHA256",
            now=T0,
        )

    registered = ledger.register(
        artifact_id="perf-verify",
        manifest_hash="M",
        artifact_hash="A",
        key_id="k1",
        signature_algorithm="HMAC-SHA256",
        now=T0,
    )[0]

    def ledger_verify() -> None:
        ledger.verify(
            artifact_id="perf-verify",
            manifest_hash=registered.manifest_hash,
            artifact_hash=registered.artifact_hash,
        )

    def hmac_sign() -> None:
        provider.sign("k1", b"payload", at=T0)

    signature = provider.sign("k1", b"payload", at=T0)

    def hmac_verify() -> None:
        provider.verify("k1", b"payload", signature, at=T0)

    def statuses() -> None:
        for value in (
            list(sr.QUALITY_STATUSES)
            + list(sr.CLASSIFICATION_ONLY)
            + list(sr.ELIGIBILITY_RESULTS)
            + list(sr.JOB_STATUSES)
        ):
            sr.describe(value).as_dict()

    buffer = io.StringIO()

    def cli() -> None:
        with redirect_stdout(buffer), redirect_stderr(buffer):
            cc.run_cli(lambda _argv: cc.result_from_status("PASS", payload={"ok": True}))

    scenarios = [
        ("shadow_evaluate_156", shadow),
        ("cache_identity", identity),
        ("cache_hit", cache_hit),
        ("cache_miss", cache_miss),
        ("scheduler_cycle", scheduler_cycle),
        ("scheduler_recovery_scan", recovery),
        ("ledger_register", ledger_register),
        ("ledger_verify", ledger_verify),
        ("hmac_sign", hmac_sign),
        ("hmac_verify", hmac_verify),
        ("status_mapping", statuses),
        ("cli_typed_result", cli),
    ]
    results = []
    for name, fn in scenarios:
        samples = _measure(fn, args.iterations)
        row = _summarize(name, samples)
        row["samples_ms"] = [round(value, 6) for value in samples]
        results.append(row)

    payload = {
        "session": args.session,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "cpu_count": os.cpu_count(),
        "iterations": args.iterations,
        "state": "warm",
        "label": "DISPOSABLE_BENCHMARK_ONLY",
        "results": results,
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
