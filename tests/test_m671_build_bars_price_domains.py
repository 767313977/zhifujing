"""M6.7.1 B3：build_bars 价格域与兼容性测试。"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services import patterns  # noqa: E402


def _records(n: int = 5) -> list[dict]:
    start = date(2026, 1, 5)
    rows = []
    for index in range(n):
        rows.append(
            {
                "date": start + timedelta(days=index),
                "open": 10.0 + index,
                "high": 10.5 + index,
                "low": 9.5 + index,
                "close": 10.0 + index,
                "volume": 1000.0,
                "amount": 10000.0,
                "pct_chg": 0.0 if index == 0 else 1.0,
            }
        )
    return rows


def test_return_chain_bars_are_marked_synthetic() -> None:
    bars = patterns.build_return_chain_bars(_records(), "600519")
    assert bars.price_domain == "SYNTHETIC_RETURN_CHAIN"
    assert bars.price_metadata["adjustment_type"] == "NONE"
    assert bars.price_metadata["is_estimated"] is True
    assert bars.price_metadata["factor_source"] is None


def test_legacy_build_bars_is_deprecated_but_compatible() -> None:
    with pytest.warns(DeprecationWarning):
        bars = patterns.build_bars(_records(), "600519")
    assert bars.price_domain == "SYNTHETIC_RETURN_CHAIN"
    assert len(bars) == 5


def test_arrays_path_also_marks_synthetic() -> None:
    rows = _records()
    bars = patterns.build_bars_from_arrays(
        dates=[row["date"] for row in rows],
        open_=[row["open"] for row in rows],
        high=[row["high"] for row in rows],
        low=[row["low"] for row in rows],
        close=[row["close"] for row in rows],
        volume=[row["volume"] for row in rows],
        amount=[row["amount"] for row in rows],
        pct_chg=[row["pct_chg"] for row in rows],
        code="600519",
    )
    assert bars.price_domain == "SYNTHETIC_RETURN_CHAIN"


def test_empty_sequence_still_rejected() -> None:
    with pytest.raises(ValueError):
        patterns.build_return_chain_bars([], "600519")
