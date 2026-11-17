"""M6.7.7 B3：Scheduler soak 冒烟（完整 10 分钟见报告）。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import m677_scheduler_soak as soak  # noqa: E402


def test_short_soak_keeps_invariants() -> None:
    result = soak.run_soak(0.05, report_every_seconds=0.01)
    summary = result["summary"]
    assert summary["jobs"] > 0
    assert summary["terminal_violations"] == 0
    assert summary["duplicate_results"] == 0
    assert summary["lost_jobs"] == 0
    assert summary["retry_rate"] >= 0
    assert summary["label"] == "DISPOSABLE_BENCHMARK_ONLY"


def test_soak_emits_capacity_rows() -> None:
    result = soak.run_soak(0.12, report_every_seconds=0.02)
    assert len(result["rows"]) >= 1
    row = result["rows"][0]
    assert "throughput_jobs_s" in row
    assert row["db_bytes"] > 0
