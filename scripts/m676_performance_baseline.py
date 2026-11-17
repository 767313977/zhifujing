"""M6.7.6 B11：可复现性能基线。

只测本地合成 fixture，不连接真实供应商/研究库，不宣称“优化百分比”。
用法：

    python scripts/m676_performance_baseline.py --rounds 5 --iterations 200
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.api import shadow_gateway as sg  # noqa: E402
from app.services.trend_engine import api_cache_runtime as api_cache  # noqa: E402
from app.services.trend_engine import artifact_key_provider as kp  # noqa: E402
from app.services.trend_engine import artifact_ledger as al  # noqa: E402
from app.services.trend_engine import cli_contract as cc  # noqa: E402
from app.services.trend_engine import job_store as js  # noqa: E402
from app.services.trend_engine import status_registry as sr  # noqa: E402
from app.services.trend_engine.api_endpoint_inventory import API_ENDPOINT_CLASSIFICATION  # noqa: E402

REPORT_DIR = ROOT / "reports/trend_engine/m676"
T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")


def _cpu() -> str:
    value = platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER") or "unknown"
    return " ".join(value.split())[:80]


def _ram_gb() -> str:
    if os.name != "nt":
        return "unknown"
    try:
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return f"{status.ullTotalPhys / 1024 ** 3:.1f}"
    except Exception:  # noqa: BLE001 - 环境信息缺失不影响基准
        return "unknown"


def _git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return result.stdout.strip()


def _percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(ratio * (len(ordered) - 1)))))
    return ordered[index]


def _measure(fn, *, rounds: int, iterations: int) -> list[float]:
    samples: list[float] = []
    for _ in range(rounds):
        for _ in range(iterations):
            started = time.perf_counter()
            fn()
            samples.append((time.perf_counter() - started) * 1000.0)
    return samples


def _row(name: str, samples: list[float], note: str = "") -> dict:
    mean = statistics.fmean(samples) if samples else 0.0
    stdev = statistics.pstdev(samples) if len(samples) > 1 else 0.0
    p50 = _percentile(samples, 0.50)
    p95 = _percentile(samples, 0.95)
    p99 = _percentile(samples, 0.99)
    throughput = 1000.0 / mean if mean > 0 else 0.0
    cv = (stdev / mean) if mean > 0 else 0.0
    noisy = "INCONCLUSIVE" if (cv > 0.5 or (p50 > 0 and p95 / p50 > 3.0)) else "STABLE"
    return {
        "benchmark": name,
        "rounds": "",
        "samples": len(samples),
        "p50_ms": round(p50, 6),
        "p95_ms": round(p95, 6),
        "p99_ms": round(p99, 6),
        "mean_ms": round(mean, 6),
        "stdev_ms": round(stdev, 6),
        "throughput_ops_s": round(throughput, 2),
        "cv": round(cv, 4),
        "status": noisy,
        "note": note,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--iterations", type=int, default=200)
    args = parser.parse_args()
    rounds, iterations = args.rounds, args.iterations
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    temp = Path(tempfile.mkdtemp(prefix="m676-perf-"))
    store_path = temp / "jobs.db"
    ledger_path = temp / "ledger.db"
    store = js.open_job_store(store_path, create=True, busy_timeout_ms=5000)
    ledger = al.ArtifactLedger(ledger_path, create=True)
    provider = kp.InMemoryKeyProvider([kp.KeyRecord(key_id="k1", secret=b"perf-synthetic-secret")])

    endpoint_ids = sorted(API_ENDPOINT_CLASSIFICATION)
    counter = {"n": 0}

    def shadow_one() -> None:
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

    def identity_one() -> None:
        counter["n"] += 1
        api_cache.display_cache_key(
            "bench.identity",
            {"symbol": "600519", "i": counter["n"] % 1000},
            dataset_fingerprint="2026-11-17|2026-11-17",
        )

    cache_key = api_cache.display_cache_key("bench.hit", {"symbol": "600519"})
    cache_value = api_cache.wrap_cache_value(cache_key, {"rows": 10}, query_mode="CURRENT_SNAPSHOT_ONLY")

    def cache_hit() -> None:
        api_cache.unwrap_cache_value(cache_value, key=cache_key, query_mode="CURRENT_SNAPSHOT_ONLY")

    other_key = api_cache.display_cache_key("bench.hit", {"symbol": "000001"})

    def cache_miss() -> None:
        api_cache.unwrap_cache_value(cache_value, key=other_key, query_mode="CURRENT_SNAPSHOT_ONLY")

    memo: dict[str, object] = {cache_key: cache_value}

    def request_memo() -> None:
        memo.get(cache_key)

    def cache_invalidation() -> None:
        bucket = dict(memo)
        bucket.clear()

    def schedule_and_claim() -> None:
        counter["n"] += 1
        context = js.st.JobContext(
            job_type="bench",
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
        context = js.st.JobContext(
            job_type="recovery-bench",
            target_date=date(2026, 11, 17),
            data_revision="rev-1",
            calendar_version="cal-1",
            observed_at=T0,
            params={"i": index},
        )
        store.enqueue(context, payload_hash=f"R{index}", now=T0)

    def recovery_scan() -> None:
        store.recover_stale_running(now=T0)

    out_buffer = io.StringIO()

    def cli_mapping() -> None:
        with redirect_stdout(out_buffer), redirect_stderr(out_buffer):
            cc.run_cli(lambda _argv: cc.result_from_status("PASS", payload={"ok": True}))

    def hmac_sign() -> None:
        provider.sign("k1", b"artifact-payload", at=T0)

    signature = provider.sign("k1", b"artifact-payload", at=T0)

    def hmac_verify() -> None:
        provider.verify("k1", b"artifact-payload", signature, at=T0)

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

    def status_mapping() -> None:
        for value in (
            list(sr.QUALITY_STATUSES)
            + list(sr.CLASSIFICATION_ONLY)
            + list(sr.ELIGIBILITY_RESULTS)
            + list(sr.JOB_STATUSES)
        ):
            sr.describe(value).as_dict()

    def route_inventory() -> None:
        for endpoint_id in endpoint_ids:
            API_ENDPOINT_CLASSIFICATION[endpoint_id]

    scenarios = [
        ("shadow_evaluate_one_endpoint", shadow_one, "156 端点轮转"),
        ("route_inventory_validation", route_inventory, "全量分类遍历"),
        ("cache_identity_build", identity_one, "11 维身份"),
        ("cache_hit", cache_hit, "信封解包"),
        ("cache_miss", cache_miss, "键不符"),
        ("request_memoization", request_memo, "请求内 dict"),
        ("cache_invalidation", cache_invalidation, "清空副本"),
        ("scheduler_enqueue_claim_succeed", schedule_and_claim, "disposable SQLite"),
        ("scheduler_recovery_scan", recovery_scan, "50 个 job 无 stale"),
        ("cli_typed_result", cli_mapping, "run_cli + emit"),
        ("artifact_hmac_sign", hmac_sign, "合成 key"),
        ("artifact_hmac_verify", hmac_verify, "合成 key"),
        ("ledger_register", ledger_register, "append-only"),
        ("ledger_verify", ledger_verify, "已登记"),
        ("status_mapping_all", status_mapping, "23 个状态"),
    ]

    rows = []
    for name, fn, note in scenarios:
        samples = _measure(fn, rounds=rounds, iterations=iterations)
        row = _row(name, samples, note)
        row["rounds"] = rounds
        rows.append(row)
        print(f"{name}: p50={row['p50_ms']}ms p95={row['p95_ms']}ms {row['status']}")

    meta = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "commit": _git("rev-parse", "HEAD"),
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu": _cpu(),
        "cpu_count": os.cpu_count(),
        "ram_gb": _ram_gb(),
        "storage": "unknown",
        "sqlite": sqlite3.sqlite_version,
        "worker_count": 1,
        "fixture": "synthetic（无真实供应商/研究库）",
        "state": "warm",
        "rounds": rounds,
        "iterations": iterations,
        "command": "python scripts/m676_performance_baseline.py",
    }
    (REPORT_DIR / "11-performance-environment.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    out = REPORT_DIR / "11-performance-results.csv"
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({"rows": len(rows), "file": out.name}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
