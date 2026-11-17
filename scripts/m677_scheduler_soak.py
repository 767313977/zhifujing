"""M6.7.7 B3：Scheduler soak / 容量（DISPOSABLE_BENCHMARK_ONLY）。

用法：
    python scripts/m677_scheduler_soak.py --minutes 10
输出：
    reports/trend_engine/m677/03-scheduler-capacity-results.csv
"""

from __future__ import annotations

import argparse
import csv
import gc
import json
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.trend_engine import job_store as js  # noqa: E402

REPORT_DIR = ROOT / "reports/trend_engine/m677"
T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")


def _pct(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(ratio * (len(ordered) - 1)))))
    return ordered[index]


def _ctx(index: int) -> js.st.JobContext:
    return js.st.JobContext(
        job_type="soak",
        target_date=date(2026, 11, 17),
        data_revision="rev-1",
        calendar_version="cal-1",
        observed_at=T0,
        params={"i": index},
    )


def run_soak(minutes: float, *, report_every_seconds: float = 60.0) -> dict:
    temp = Path(tempfile.mkdtemp(prefix="m677-soak-"))
    store = js.open_job_store(temp / "soak.db", create=True, busy_timeout_ms=10000)
    started = time.perf_counter()
    deadline = started + minutes * 60.0
    index = 0
    rows: list[dict] = []
    claim_latencies: list[float] = []
    complete_latencies: list[float] = []
    queue_waits: list[float] = []
    retry_count = 0
    crash_count = 0
    cancel_count = 0
    errors: dict[str, int] = {}
    last_report = started
    minute_stats = {"jobs": 0, "claimed": 0, "succeeded": 0, "errors": 0}

    while time.perf_counter() < deadline:
        index += 1
        moment = T0 + timedelta(seconds=index)
        job_id = store.enqueue(_ctx(index), payload_hash=f"P{index}", now=moment).job_id
        claimed_at = time.perf_counter()
        try:
            record = store.claim(job_id, worker_id=f"w{index % 7}", lease_seconds=1, now=moment)
        except js.JobStoreError as exc:
            errors[type(exc).__name__] = errors.get(type(exc).__name__, 0) + 1
            minute_stats["errors"] += 1
            continue
        claim_latencies.append((time.perf_counter() - claimed_at) * 1000.0)
        queue_waits.append(
            max(0.0, (datetime.fromisoformat(record.started_at) - datetime.fromisoformat(record.scheduled_at)).total_seconds())
        )
        bucket = index % 10
        try:
            if bucket < 6:
                store.succeed(job_id, worker_id=f"w{index % 7}", now=moment)
                minute_stats["succeeded"] += 1
            elif bucket < 8:
                store.fail(
                    job_id,
                    worker_id=f"w{index % 7}",
                    retryable=True,
                    error_class="RETRYABLE_TRANSIENT",
                    error_code="SOAK_RETRY",
                    retry_delay_seconds=0,
                    now=moment,
                )
                retry_count += 1
            elif bucket == 8:
                store.cancel(job_id, now=moment)
                cancel_count += 1
            else:
                # 故意不完成，等待 lease 过期恢复（每 50 次做一次 recover）
                crash_count += 1
        finally:
            complete_latencies.append((time.perf_counter() - claimed_at) * 1000.0)
        minute_stats["jobs"] += 1
        minute_stats["claimed"] += 1
        if index % 50 == 0:
            recover_moment = moment + timedelta(seconds=30)
            store.recover_stale_running(now=recover_moment)
            store.promote_due_retries(now=recover_moment)
        if index % 200 == 0:
            gc.collect()
        now = time.perf_counter()
        if now - last_report >= report_every_seconds:
            elapsed = now - started
            rows.append(
                {
                    "elapsed_s": round(elapsed, 1),
                    **minute_stats,
                    "throughput_jobs_s": round(minute_stats["jobs"] / max(1.0, now - last_report), 2),
                    "retry_total": retry_count,
                    "crash_total": crash_count,
                    "cancel_total": cancel_count,
                    "db_bytes": store.path.stat().st_size,
                }
            )
            minute_stats = {"jobs": 0, "claimed": 0, "succeeded": 0, "errors": 0}
            last_report = now

    # 收尾：恢复所有 stale，检查不变量
    store.recover_stale_running(now=T0 + timedelta(days=1))
    store.promote_due_retries(now=T0 + timedelta(days=1))
    counts = store.counts_by_state()
    connection = sqlite3.connect(str(store.path))
    try:
        terminal_violations = connection.execute(
            "SELECT COUNT(*) FROM jobs WHERE state IN"
            " ('SUCCEEDED','FAILED_FINAL','CANCELLED','EXPIRED') AND finished_at IS NULL"
        ).fetchone()[0]
        duplicate_results = connection.execute(
            "SELECT COUNT(*) FROM (SELECT job_id FROM job_attempts"
            " WHERE state='SUCCEEDED' GROUP BY job_id HAVING COUNT(*) > 1)"
        ).fetchone()[0]
        pending_retries = connection.execute(
            "SELECT COUNT(*) FROM jobs WHERE state='SCHEDULED' AND attempt_number > 0"
        ).fetchone()[0]
        never_claimed = connection.execute(
            "SELECT COUNT(*) FROM jobs WHERE state='SCHEDULED' AND attempt_number = 0"
        ).fetchone()[0]
    finally:
        connection.close()
    lost_jobs = never_claimed + counts.get("RUNNING", 0)
    summary = {
        "minutes": minutes,
        "jobs": index,
        "claim_p50_ms": round(statistics.median(claim_latencies), 3),
        "claim_p95_ms": round(_pct(claim_latencies, 0.95), 3),
        "claim_p99_ms": round(_pct(claim_latencies, 0.99), 3),
        "completion_p95_ms": round(_pct(complete_latencies, 0.95), 3),
        "queue_wait_p95_s": round(_pct(queue_waits, 0.95), 3),
        "retry_rate": round(retry_count / max(1, index), 4),
        "crash_injected": crash_count,
        "cancelled": cancel_count,
        "state_counts": counts,
        "terminal_violations": terminal_violations,
        "duplicate_results": duplicate_results,
        "pending_retries": pending_retries,
        "lost_jobs": lost_jobs,
        "error_distribution": errors,
        "db_bytes": store.path.stat().st_size,
        "label": "DISPOSABLE_BENCHMARK_ONLY",
    }
    return {"summary": summary, "rows": rows}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=10.0)
    args = parser.parse_args()
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    result = run_soak(args.minutes)
    out = REPORT_DIR / "03-scheduler-capacity-results.csv"
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(result["rows"][0]) if result["rows"] else ["elapsed_s"])
        writer.writeheader()
        writer.writerows(result["rows"])
    (REPORT_DIR / "03-scheduler-soak-summary.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
