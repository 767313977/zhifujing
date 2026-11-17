"""M6.7.7 B2：Scheduler 多进程竞争压力矩阵（DISPOSABLE_BENCHMARK_ONLY）。

只使用系统临时目录中的 disposable SQLite；不连接任何现有研究库。

用法：
    python scripts/m677_scheduler_contention.py --repeats 5
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "reports/trend_engine/m677"
WORKER = ROOT / "scripts/m677_job_worker.py"
T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")


def _seed(path: Path, count: int) -> None:
    sys.path.insert(0, str(ROOT / "backend"))
    from app.services.trend_engine import job_store as js

    js.open_job_store(path, create=True, busy_timeout_ms=30000)
    context = js.st.JobContext(
        job_type="contention",
        target_date=date(2026, 11, 17),
        data_revision="rev-1",
        calendar_version="cal-1",
        observed_at=T0,
    )
    connection = sqlite3.connect(str(path), isolation_level=None, timeout=30)
    try:
        connection.execute("BEGIN IMMEDIATE")
        for index in range(count):
            job_id = f"job-seed-{index:06d}"
            key = js.st.build_idempotency_key(
                js.st.JobContext(**{**context.__dict__, "params": {"i": index}})
            )
            connection.execute(
                "INSERT INTO jobs(job_id, idempotency_key, payload_hash, job_type,"
                " target_trading_date, original_context_json, data_revision,"
                " calendar_version, query_mode, state, attempt_number, max_attempts,"
                " created_at, scheduled_at, schema_version)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    job_id,
                    key,
                    f"P{index}",
                    "contention",
                    "2026-11-17",
                    json.dumps({"i": index}),
                    "rev-1",
                    "cal-1",
                    "CURRENT_SNAPSHOT_ONLY",
                    "SCHEDULED",
                    0,
                    3,
                    "2026-11-17T07:05:00.000000+00:00",
                    "2026-11-17T07:05:00.000000+00:00",
                    1,
                ),
            )
        connection.execute("COMMIT")
    finally:
        connection.close()


def _run_session(workers: int, jobs: int, repeat: int) -> dict:
    temp = Path(tempfile.mkdtemp(prefix="m677-contention-"))
    db = temp / "jobs.db"
    _seed(db, jobs)
    job_file = temp / "jobs.json"
    connection = sqlite3.connect(str(db))
    try:
        job_ids = [row[0] for row in connection.execute("SELECT job_id FROM jobs")]
    finally:
        connection.close()
    job_file.write_text(json.dumps(job_ids), encoding="utf-8")

    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "backend")
    started = time.perf_counter()
    processes = [
        subprocess.Popen(
            [
                sys.executable,
                str(WORKER),
                "--db",
                str(db),
                "--mode",
                "claim-all",
                "--worker",
                f"w{index}",
                "--job-ids",
                str(job_file),
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for index in range(workers)
    ]
    payloads = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=1800)
        lines = [line for line in stdout.splitlines() if line.strip()]
        payloads.append(json.loads(lines[-1]) if lines else {"error": stderr[-300:]})
    elapsed = time.perf_counter() - started

    connection = sqlite3.connect(str(db))
    try:
        duplicate_claims = connection.execute(
            "SELECT COUNT(*) FROM (SELECT job_id FROM job_attempts GROUP BY job_id HAVING COUNT(*) > 1)"
        ).fetchone()[0]
        lost = connection.execute(
            "SELECT COUNT(*) FROM jobs WHERE state='SCHEDULED'"
        ).fetchone()[0]
        running = connection.execute(
            "SELECT COUNT(*) FROM jobs WHERE state='RUNNING'"
        ).fetchone()[0]
        attempt_sum = connection.execute("SELECT SUM(attempt_number) FROM jobs").fetchone()[0] or 0
    finally:
        connection.close()
    db_size = db.stat().st_size
    shutil.rmtree(temp, ignore_errors=True)
    return {
        "workers": workers,
        "jobs": jobs,
        "repeat": repeat,
        "claimed": sum(int(p.get("claimed", 0)) for p in payloads),
        "worker_errors": sum(int(p.get("errors", 0)) for p in payloads),
        "duplicate_claims": duplicate_claims,
        "lost_jobs": lost,
        "running_jobs": running,
        "attempt_sum": attempt_sum,
        "elapsed_s": round(elapsed, 3),
        "jobs_per_s": round(jobs / elapsed, 2) if elapsed else 0,
        "db_bytes": db_size,
        "journal_mode": "delete(default)",
        "busy_timeout_ms": 30000,
        "label": "DISPOSABLE_BENCHMARK_ONLY",
        "error_payloads": [p for p in payloads if "error" in p],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--quick", action="store_true", help="只跑 100/1000，用于本地验证")
    args = parser.parse_args()
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    matrix = [2, 4, 8, 16]
    job_counts = [100, 1000] if args.quick else [100, 1000, 10000]
    rows = []
    for jobs in job_counts:
        repeats = args.repeats if jobs <= 1000 else max(1, args.repeats // 5)
        for workers in matrix:
            for repeat in range(1, repeats + 1):
                row = _run_session(workers, jobs, repeat)
                rows.append(row)
                print(json.dumps(row, ensure_ascii=False))
    out = REPORT_DIR / "02-scheduler-contention-results.csv"
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({"rows": len(rows), "file": out.name}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
