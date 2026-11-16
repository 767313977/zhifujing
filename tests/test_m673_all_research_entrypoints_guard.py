"""M6.7.3 B2：所有正式研究入口必须经过统一准入守卫。"""

from __future__ import annotations

import csv
from pathlib import Path

from app.services.trend_engine.pit_guard import evaluate_backtest_eligibility

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "reports/trend_engine/m673/02-research-entrypoint-inventory.csv"

FORMAL_ENTRIES = (
    ROOT / "scripts/backtest_patterns.py",
    ROOT / "scripts/backtest_trend_engine.py",
)


def test_formal_entries_call_unified_guard() -> None:
    for path in FORMAL_ENTRIES:
        source = path.read_text(encoding="utf-8")
        assert "evaluate_backtest_eligibility" in source, f"{path.name} 未调用统一准入"
        assert "--research-mode" in source, f"{path.name} 缺 research-mode"


def test_guard_is_not_only_cli_layer() -> None:
    for path in FORMAL_ENTRIES:
        source = path.read_text(encoding="utf-8")
        assert "require_backtest_eligible" in source, f"{path.name} 只在参数层检查"


def test_guard_blocks_strict_without_history_source() -> None:
    result = evaluate_backtest_eligibility(
        mode="STRICT_PIT", as_of_date="2026-09-30", known_at="2026-10-01", status_quality=None
    )
    assert result.eligible is False
    assert result.formal_report_allowed is False
    assert result.reasons


def test_inventory_marks_every_entry() -> None:
    assert REPORT.exists(), "缺少研究入口矩阵"
    rows = list(csv.DictReader(REPORT.open(encoding="utf-8")))
    assert rows
    for row in rows:
        assert row["entry"]
        assert row["trigger"]
        assert row["current_guard"] in {"WIRED", "N/A_CURRENT_ONLY", "LIBRARY", "EXPLORATORY_ONLY"}
        assert row["bypass_risk"]
        if row["current_guard"] == "WIRED":
            assert "evaluate_backtest_eligibility" in row["guard_location"]


def test_library_entry_has_no_formal_output() -> None:
    from app.services import research_backtest

    source = Path(research_backtest.__file__).read_text(encoding="utf-8")
    assert "不生成信号" in source
    # M6.7.4：准入已下沉到库自身；库仍然不写正式报告（由调用方拿 eligible 结果再落盘）
    assert "resolve_research_eligibility(" in source
    assert "require_formal_backtest(" in source
    assert "write_text" not in source
    assert "json.dump" not in source
