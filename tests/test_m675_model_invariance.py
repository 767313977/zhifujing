"""M6.7.5 B17：模型公式/参数/交易规则不变性。"""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "reports/trend_engine/m675/17-model-invariance-matrix.csv"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest().upper()


def test_model_and_trading_files_are_unchanged() -> None:
    rows = list(csv.DictReader(MATRIX.open(encoding="utf-8")))
    assert rows
    core = [
        row
        for row in rows
        if row["file"]
        in {
            "backend/app/services/patterns.py",
            "backend/app/services/limit_rules.py",
            "backend/app/services/research_backtest.py",
            "backend/app/services/trend_engine/breakout_model.py",
            "backend/app/services/trend_engine/continuation_model.py",
            "backend/app/services/trend_engine/config.py",
            "backend/app/services/trend_engine/indicators.py",
            "backend/app/services/trend_engine/trade_sim.py",
            "backend/app/services/trend_engine/risk_engine.py",
            "backend/app/services/trend_engine/scoring.py",
            "backend/app/services/trend_engine/market_regime.py",
        }
    ]
    assert len(core) == 11
    for row in core:
        assert row["classification"] == "UNCHANGED", row["file"]
        assert _sha(ROOT / row["file"]) == row["m674_sha256"], row["file"]


def test_cli_scripts_changes_are_non_formula() -> None:
    rows = {row["file"]: row for row in csv.DictReader(MATRIX.open(encoding="utf-8"))}
    for name in ("scripts/backtest_trend_engine.py", "scripts/backtest_patterns.py"):
        row = rows[name]
        assert row["classification"] == "CHANGED_NON_FORMULA"
        assert _sha(ROOT / name) == row["current_sha256"]
        assert row["note"]


def test_slice_bars_only_adds_metadata() -> None:
    source = (ROOT / "scripts/backtest_trend_engine.py").read_text(encoding="utf-8")
    start = source.index("def slice_bars(")
    end = source.index("def _features(", start)
    body = source[start:end]
    assert "price_domain=bars.price_domain" in body
    assert "volume_missing=None if bars.volume_missing is None" in body
    assert "amount_missing=None if bars.amount_missing is None" in body
    assert "open=" in body and "high=" in body and "low=" in body and "close=" in body


def test_research_backtest_cost_and_limit_rules_untouched() -> None:
    source = (ROOT / "backend/app/services/research_backtest.py").read_text(encoding="utf-8")
    assert "cost_bps" in source
    assert "_entry_limit_up" in source and "_exit_limit_down" in source
    assert "T+1" in source or "next_open" in source
