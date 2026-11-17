"""M6.7.7 B14：本地质量门禁可执行性。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import m677_quality_gates as gates  # noqa: E402


def test_quality_gates_all_pass() -> None:
    assert gates.main() == 0


def test_gate_matrix_exists_and_has_no_fail() -> None:
    import csv

    path = ROOT / "reports/trend_engine/m677/14-ci-gate-matrix.csv"
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert len(rows) >= 10
    assert [row["gate"] for row in rows if row["status"] == "FAIL"] == []
