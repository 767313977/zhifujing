"""M6.7.7 B8/B9：跨进程性能 runner（5 个独立 session）。

输出：
- reports/trend_engine/m677/08-performance-repeatability-results.csv
- reports/trend_engine/m677/08-performance-raw-samples.json
- reports/trend_engine/m677/09-performance-stable-candidates.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/trend_engine/m677"
HARNESS = ROOT / "scripts/m677_performance_harness.py"
STABILITY_CV = 0.15
STABILITY_P95_RATIO = 3.0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sessions", type=int, default=5)
    parser.add_argument("--iterations", type=int, default=200)
    args = parser.parse_args()
    REPORT.mkdir(parents=True, exist_ok=True)

    sessions = []
    for session in range(1, args.sessions + 1):
        result = subprocess.run(
            [
                sys.executable,
                str(HARNESS),
                "--session",
                str(session),
                "--iterations",
                str(args.iterations),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=3600,
        )
        if result.returncode != 0:
            raise SystemExit(f"session {session} failed: {result.stderr[-1000:]}")
        sessions.append(json.loads(result.stdout.strip().splitlines()[-1]))

    by_benchmark: dict[str, list[dict]] = {}
    raw: dict[str, list[dict]] = {}
    for session in sessions:
        for row in session["results"]:
            by_benchmark.setdefault(row["benchmark"], []).append(row)
            raw.setdefault(row["benchmark"], []).append(
                {"session": session["session"], "samples_ms": row["samples_ms"]}
            )

    rows = []
    stable_rows = []
    for name, items in by_benchmark.items():
        medians = [item["median_ms"] for item in items]
        p95s = [item["p95_ms"] for item in items]
        aggregate_median = statistics.median(medians)
        aggregate_mad = statistics.median([abs(value - aggregate_median) for value in medians])
        cv = (aggregate_mad / aggregate_median) if aggregate_median else 0.0
        worst_p95_ratio = max(item["p95_over_p50"] for item in items)
        status = (
            "STABLE"
            if cv <= STABILITY_CV and worst_p95_ratio <= STABILITY_P95_RATIO
            else "INCONCLUSIVE"
        )
        rows.append(
            {
                "benchmark": name,
                "sessions": len(items),
                "median_of_medians_ms": round(aggregate_median, 6),
                "mad_of_medians_ms": round(aggregate_mad, 6),
                "cv_across_sessions": round(cv, 4),
                "min_p95_ms": round(min(p95s), 6),
                "max_p95_ms": round(max(p95s), 6),
                "max_p95_over_p50": round(worst_p95_ratio, 3),
                "status": status,
            }
        )
        if status == "STABLE":
            stable_rows.append(
                {
                    "benchmark": name,
                    "median_ms": round(aggregate_median, 6),
                    "proposed_warning_p95_ms": round(max(p95s) * 1.5, 6),
                    "basis": "5 sessions median MAD/CV + worst p95",
                }
            )

    with (REPORT / "08-performance-repeatability-results.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with (REPORT / "08-performance-raw-samples.json").open("w", encoding="utf-8") as handle:
        json.dump(raw, handle, ensure_ascii=False, indent=2)
    with (REPORT / "09-performance-stable-candidates.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["benchmark", "median_ms", "proposed_warning_p95_ms", "basis"],
        )
        writer.writeheader()
        writer.writerows(stable_rows)

    print(
        json.dumps(
            {
                "sessions": len(sessions),
                "benchmarks": len(rows),
                "stable": len(stable_rows),
                "inconclusive": len(rows) - len(stable_rows),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
