"""M6.7.4 B6：volume / amount mask 全消费者闭环。"""

from __future__ import annotations

import ast
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from app.services import patterns, pools
from app.services.patterns import (
    QUANTITY_MASK_UNAVAILABLE,
    QUANTITY_OK,
    amount_at,
    build_bars_from_arrays,
    build_return_chain_bars,
    quantity_status,
    volume_at,
    volume_series,
)
from app.services.trend_engine import volume_price

ROOT = Path(__file__).resolve().parents[1]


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


def _bars(count: int = 30, **overrides):
    return build_return_chain_bars([_row(index, **overrides) for index in range(count)], "600000")


def test_true_zero_is_valid_observation() -> None:
    bars = _bars(1, volume=0.0, amount=0.0)
    reading = volume_at(bars, 0)
    assert reading.valid is True
    assert reading.value == 0.0
    assert reading.status == QUANTITY_OK
    assert amount_at(bars, 0).value == 0.0
    assert quantity_status(bars) == QUANTITY_OK


def test_missing_is_not_zero() -> None:
    bars = _bars(1, volume=None, amount=None)
    assert volume_at(bars, 0).value is None
    assert volume_at(bars, 0).valid is False
    assert volume_at(bars, 0).status == "VOLUME_MISSING"
    assert amount_at(bars, 0).status == "AMOUNT_MISSING"
    assert np.isnan(volume_series(bars)[0])
    assert quantity_status(bars) == "VOLUME_MISSING"


def test_single_field_missing_does_not_contaminate_other() -> None:
    volume_missing = _bars(2, volume=None)
    assert volume_at(volume_missing, 0).valid is False
    assert amount_at(volume_missing, 0).valid is True

    amount_missing = _bars(2, amount=None)
    assert volume_at(amount_missing, 0).valid is True
    assert amount_at(amount_missing, 0).valid is False


def test_slice_preserves_masks_as_views() -> None:
    rows = [_row(index, volume=None if index == 259 else 1000.0, amount=None) for index in range(260)]
    bars = build_return_chain_bars(rows, "600000")
    sliced = pools._slice_bars(bars, rows[-1]["date"], rows[0]["date"])
    assert sliced is not None
    assert sliced.volume_missing is not None and sliced.volume_missing[-1]
    assert sliced.amount_missing is not None and sliced.amount_missing.all()


def test_volume_dependent_indicators_become_unavailable() -> None:
    rows = [_row(index) for index in range(40)]
    rows[-1] = _row(39, volume=None)
    bars = build_return_chain_bars(rows, "600000")
    assert patterns._volume_ratio(bars, 5) == 0.0  # 不可用 → 0（不伪造放量）
    state = volume_price.evaluate(bars)
    assert state.vol_ratio5 is None
    assert state.amount_ratio5 is not None  # 成交额本身仍然完整
    assert "成交量比" in state.missing


def test_pure_price_indicator_still_works_with_missing_quantity() -> None:
    bars = _bars(200, volume=None, amount=None)
    assert float(bars.close[-1]) > 0
    # 价格类判定不依赖量额，缺失时仍可返回布尔结论
    assert isinstance(patterns.is_oversold(bars), bool)


def test_mask_loss_fails_closed() -> None:
    rows = [_row(index) for index in range(10)]
    bars = build_return_chain_bars(rows, "600000")
    legacy = patterns.Bars(
        dates=bars.dates,
        open=bars.open,
        high=bars.high,
        low=bars.low,
        close=bars.close,
        volume=bars.volume,
        amount=bars.amount,
        pct_chg=bars.pct_chg,
        code=bars.code,
    )
    assert quantity_status(legacy) == QUANTITY_MASK_UNAVAILABLE
    assert np.isnan(volume_series(legacy)).all()
    reading = volume_at(legacy, 0)
    assert reading.valid is False and reading.value is None
    assert reading.status == QUANTITY_MASK_UNAVAILABLE


def test_export_does_not_render_missing_as_zero() -> None:
    bars = _bars(1, volume=None, amount=None)
    payload = {
        "volume": volume_at(bars, 0).value,
        "amount": amount_at(bars, 0).value,
        "quantity_status": quantity_status(bars),
    }
    assert payload["volume"] is None and payload["amount"] is None
    assert payload["quantity_status"] != QUANTITY_OK


def test_arrays_path_mask_survives_constructor() -> None:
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
    assert volume_at(bars, 0).valid is True
    assert volume_at(bars, 1).valid is False
    assert amount_at(bars, 1).status == "AMOUNT_MISSING"


def _direct_quantity_reads(path: Path) -> list[tuple[int, str]]:
    """找出绕过 accessor 直接读 `bars.volume` / `bars.amount` 的代码行。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    accessor_nodes: set[int] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in {
            "volume_series",
            "amount_series",
            "_quantity_at",
            "quantity_status",
            "volume_at",
            "amount_at",
            "_masked_quantity",
        }:
            accessor_nodes.update(id(child) for child in ast.walk(node))
    hits = []
    for node in ast.walk(tree):
        if id(node) in accessor_nodes:
            continue
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == "bars" and node.attr in {"volume", "amount"}:
                hits.append((node.lineno, node.attr))
    return hits


def test_patterns_consumers_go_through_accessor() -> None:
    hits = _direct_quantity_reads(ROOT / "backend/app/services/patterns.py")
    assert not hits, f"仍有直接读取：{hits}"


def test_backtest_slice_keeps_masks() -> None:
    source = (ROOT / "scripts/backtest_trend_engine.py").read_text(encoding="utf-8")
    assert "volume_missing=None if bars.volume_missing is None" in source
    assert "amount_missing=None if bars.amount_missing is None" in source
    assert "price_domain=bars.price_domain" in source


def test_volume_price_and_research_screen_use_accessors() -> None:
    volume_price_source = (ROOT / "backend/app/services/trend_engine/volume_price.py").read_text(
        encoding="utf-8"
    )
    assert "volume_series(bars)" in volume_price_source
    assert "amount_series(bars)" in volume_price_source
    assert "bars.volume" not in volume_price_source
    assert "bars.amount" not in volume_price_source

    screen_source = (ROOT / "backend/app/services/research_screen.py").read_text(encoding="utf-8")
    assert "amount_series(bars)" in screen_source
    assert "amount = bars.amount" not in screen_source
