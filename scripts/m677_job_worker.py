"""M6.7.7 B2：scheduler 多进程测试 worker（仅 disposable DB）。

由 `tests/test_m677_scheduler_multiprocess.py` 以子进程方式调用；不连接任何
现有研究库，也不在生产路径使用。

用法示例：
    python scripts/m677_job_worker.py --db <path> --mode claim-one --job-id job-x
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.trend_engine import job_store as js  # noqa: E402

T0 = datetime.fromisoformat("2026-11-17T15:05:00+08:00")


def _context(worker: str, key: str) -> js.st.JobContext:
    return js.st.JobContext(
        job_type="m677-bench",
        target_date=date(2026, 11, 17),
        data_revision="rev-1",
        calendar_version="cal-1",
        observed_at=T0,
        params={"key": key},
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--mode", required=True)
    parser.add_argument("--worker", default="w0")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--job-id", default="")
    parser.add_argument("--job-ids", default="")
    parser.add_argument("--busy-timeout-ms", type=int, default=10000)
    parser.add_argument("--lease-seconds", type=int, default=300)
    args = parser.parse_args()

    store = js.open_job_store(
        args.db, create=False, busy_timeout_ms=args.busy_timeout_ms
    )
    output: dict = {"worker": args.worker, "mode": args.mode}

    if args.mode == "same-key-enqueue":
        job_ids = []
        created = 0
        for _ in range(args.count):
            result = store.enqueue(
                _context(args.worker, "same"), payload_hash="SAME-PAYLOAD", now=T0
            )
            job_ids.append(result.job_id)
            created += int(result.created)
        output.update(
            {
                "job_ids": sorted(set(job_ids)),
                "created": created,
                "state_counts": store.counts_by_state(),
            }
        )
    elif args.mode == "claim-one":
        try:
            record = store.claim(
                args.job_id, worker_id=args.worker, lease_seconds=args.lease_seconds, now=T0
            )
            output.update({"ok": True, "attempt": record.attempt_number})
        except js.JobStoreError as exc:
            output.update({"ok": False, "error": type(exc).__name__})
    elif args.mode == "claim-drain":
        job_ids = json.loads(Path(args.job_ids).read_text(encoding="utf-8"))
        random.Random(args.worker).shuffle(job_ids)
        claimed: list[str] = []
        errors: list[str] = []
        for job_id in job_ids:
            try:
                record = store.claim(job_id, worker_id=args.worker, now=T0)
                claimed.append(job_id)
                if record.attempt_number != 1:
                    errors.append(f"{job_id}:attempt={record.attempt_number}")
            except js.JobStoreError as exc:
                if type(exc).__name__ not in {"ClaimLost", "IllegalTransition"}:
                    errors.append(f"{job_id}:{type(exc).__name__}")
        output.update({"claimed": claimed, "errors": errors})
    elif args.mode == "crash-after-claim":
        store.claim(args.job_id, worker_id=args.worker, lease_seconds=5, now=T0)
        output.update({"claimed": True})
        print(json.dumps(output, ensure_ascii=False))
        sys.stdout.flush()
        os._exit(17)  # 模拟进程崩溃，不执行 finally/atexit
    elif args.mode == "crash-during-claim":
        # 在 claim 事务开始后立即退出，验证未提交事务回滚
        store.claim(args.job_id, worker_id=args.worker, lease_seconds=5, now=T0)
        os._exit(18)
    elif args.mode == "uncommitted-claim-hang":
        connection = store._connect()
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "UPDATE jobs SET state='RUNNING', attempt_number=attempt_number+1,"
            " lease_owner=?, lease_expires_at=? WHERE job_id=?",
            (args.worker, "2030-01-01T00:00:00.000000+00:00", args.job_id),
        )
        connection.execute(
            "INSERT INTO job_attempts("
            "job_id, attempt_number, state, started_at, lease_owner, observed_at,"
            " data_revision, calendar_version, input_hash)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (
                args.job_id,
                1,
                "RUNNING",
                "2026-11-17T07:05:00.000000+00:00",
                args.worker,
                None,
                "rev-1",
                "cal-1",
                "X",
            ),
        )
        output.update({"uncommitted": True})
        print(json.dumps(output, ensure_ascii=False))
        sys.stdout.flush()
        import time

        time.sleep(30)
        connection.execute("ROLLBACK")
        connection.close()
    elif args.mode == "claim-all":
        import time

        job_ids = json.loads(Path(args.job_ids).read_text(encoding="utf-8"))
        random.Random(args.worker).shuffle(job_ids)
        claimed = 0
        errors = 0
        started = time.perf_counter()
        for job_id in job_ids:
            try:
                store.claim(job_id, worker_id=args.worker, now=T0)
                claimed += 1
            except js.StoreBusy:
                errors += 1
            except js.JobStoreError:
                errors += 1
        output.update(
            {
                "claimed": claimed,
                "errors": errors,
                "elapsed_s": round(time.perf_counter() - started, 3),
            }
        )
    elif args.mode == "hold-lock":
        connection = store._connect()
        connection.execute("BEGIN IMMEDIATE")
        output.update({"locked": True})
        print(json.dumps(output, ensure_ascii=False))
        sys.stdout.flush()
        import time

        time.sleep(float(args.count))
        connection.execute("ROLLBACK")
        connection.close()
    else:
        output.update({"error": f"unknown mode {args.mode}"})
        print(json.dumps(output, ensure_ascii=False))
        return 2

    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
