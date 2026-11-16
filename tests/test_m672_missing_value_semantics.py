"""M6.7.2 B7：缺失值语义（null / zero / NaN / inf）。"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.services.patterns import MissingBarValue, build_return_chain_bars, usable_bar


def _row(index: int, **overrides) -> dict:
    row = {
        "date": date(2026, 1, 5) + timedelta(days=index),
        "open": 10.0,
        "high": 10.5,
        "low": 9.5,
        "close": 10.2,
        "volume": 1000.0,
        "amount": 10200.0,
        "pct_chg": 1.0,
    }
    row.update(overrides)
    return row


@pytest.mark.parametrize("field", ["open", "high", "low", "close", "pct_chg"])
def test_none_required_field_is_rejected(field: str) -> None:
    with pytest.raises(MissingBarValue):
        build_return_chain_bars([_row(0), _row(1, **{field: None})], "600000")
    assert usable_bar(_row(0, **{field: None})) is False


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_required_field_is_rejected(value: float) -> None:
    with pytest.raises(MissingBarValue):
        build_return_chain_bars([_row(0), _row(1, close=value)], "600000")


def test_actual_zero_return_is_not_missing() -> None:
    bars = build_return_chain_bars([_row(0, pct_chg=0.0), _row(1, pct_chg=0.0)], "600000")
    assert float(bars.close[-1]) == pytest.approx(10.2)


def test_zero_volume_is_kept_as_zero_not_none() -> None:
    bars = build_return_chain_bars([_row(0, volume=0.0), _row(1, volume=0.0)], "600000")
    assert float(bars.volume[-1]) == 0.0


def test_missing_volume_still_falls_back_to_zero() -> None:
    bars = build_return_chain_bars([_row(0, volume=None), _row(1, volume=None)], "600000")
    assert float(bars.volume[-1]) == 0.0
