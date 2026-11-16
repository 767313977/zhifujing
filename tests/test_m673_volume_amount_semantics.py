"""M6.7.3 B4：成交量/成交额缺失与真实 0 的区分。"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from app.services.patterns import (
    MissingBarValue,
    build_bars_from_arrays,
    build_return_chain_bars,
    has_missing_amount,
    has_missing_volume,
)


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


def test_true_zero_is_not_missing() -> None:
    bars = build_return_chain_bars([_row(0, volume=0.0, amount=0.0)], "600000")
    assert float(bars.volume[-1]) == 0.0
    assert float(bars.amount[-1]) == 0.0
    assert has_missing_volume(bars) is False
    assert has_missing_amount(bars) is False


def test_none_volume_and_amount_are_flagged() -> None:
    bars = build_return_chain_bars([_row(0, volume=None, amount=None)], "600000")
    assert has_missing_volume(bars) is True
    assert has_missing_amount(bars) is True


def test_single_field_missing_is_isolated() -> None:
    volume_missing = build_return_chain_bars([_row(0, volume=None)], "600000")
    assert has_missing_volume(volume_missing) is True
    assert has_missing_amount(volume_missing) is False

    amount_missing = build_return_chain_bars([_row(0, amount=None)], "600000")
    assert has_missing_volume(amount_missing) is False
    assert has_missing_amount(amount_missing) is True


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1.0])
def test_invalid_volume_is_rejected(value: float) -> None:
    with pytest.raises(MissingBarValue):
        build_return_chain_bars([_row(0, volume=value)], "600000")


def test_arrays_path_marks_nan_as_missing() -> None:
    bars = build_bars_from_arrays(
        dates=[date(2026, 1, 5), date(2026, 1, 6)],
        open_=[10.0, 10.1],
        high=[10.0, 10.1],
        low=[10.0, 10.1],
        close=[10.0, 10.1],
        volume=[1000.0, np.nan],
        amount=[1e4, np.nan],
        pct_chg=[0.0, 1.0],
        code="600000",
    )
    assert bars.volume_missing is not None
    assert bars.volume_missing.tolist() == [False, True]
    assert bars.amount_missing is not None
    assert bars.amount_missing.tolist() == [False, True]


def test_price_only_analysis_does_not_require_amount() -> None:
    bars = build_return_chain_bars([_row(0, volume=None, amount=None), _row(1, volume=None, amount=None)], "600000")
    assert float(bars.close[-1]) == pytest.approx(10.2)


def test_slice_helper_preserves_masks() -> None:
    from app.services.pools import _slice_bars

    rows = [_row(index, volume=None if index == 0 else 1000.0, amount=None) for index in range(260)]
    bars = build_return_chain_bars(rows, "600000")
    sliced = _slice_bars(bars, rows[-1]["date"], rows[0]["date"])
    assert sliced is not None
    assert sliced.price_domain == bars.price_domain
    assert sliced.price_metadata == bars.price_metadata
    assert sliced.amount_missing is not None and sliced.amount_missing.all()
