"""M6.7.2 B2：PriceBar / SignalBar 生产接线测试。"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.services.patterns import Bars, build_return_chain_bars
from app.services.trend_engine import price_series
from app.services.trend_engine.pricing import (
    EXECUTION_POLICY,
    SIGNAL_POLICY,
    PriceDomain,
    PriceDomainViolation,
)
from app.services.trend_engine.trade_sim import DailyBar, Signal, SimConfig, simulate


def _records(closes: list[float]) -> list[dict]:
    start = date(2026, 1, 5)
    rows = []
    previous = closes[0]
    for index, close in enumerate(closes):
        pct = 0.0 if index == 0 else round((close / previous - 1) * 100, 4)
        rows.append(
            {
                "date": start + timedelta(days=index),
                "open": close,
                "high": close * 1.01,
                "low": close * 0.99,
                "close": close,
                "volume": 1000.0,
                "amount": close * 1000.0,
                "pct_chg": pct,
            }
        )
        previous = close
    return rows


def test_bars_metadata_is_synthetic_and_signal_policy_accepts() -> None:
    bars = build_return_chain_bars(_records([10.0, 10.2, 10.4]), "600000")
    metadata = price_series.ensure_series_domain(bars, SIGNAL_POLICY)
    assert metadata.price_domain is PriceDomain.SYNTHETIC_RETURN_CHAIN
    assert metadata.quality_status == "PARTIAL"
    assert metadata.is_estimated is True


def test_synthetic_bars_are_rejected_by_execution_policy() -> None:
    bars = build_return_chain_bars(_records([10.0, 10.2]), "600000")
    with pytest.raises(PriceDomainViolation):
        price_series.ensure_series_domain(bars, EXECUTION_POLICY)


def test_missing_domain_is_unknown_and_rejected() -> None:
    class Legacy:
        pass

    legacy = Legacy()
    metadata = price_series.metadata_from_bars(legacy)
    assert metadata.price_domain is PriceDomain.UNKNOWN
    with pytest.raises(PriceDomainViolation):
        price_series.ensure_series_domain(legacy, SIGNAL_POLICY)


def test_batch_summary_counts_domains() -> None:
    first = build_return_chain_bars(_records([10.0, 10.2]), "600000")
    second = build_return_chain_bars(_records([20.0, 20.2]), "000001")
    summary = price_series.summarize_bars_domains({"600000": first, "000001": second}, SIGNAL_POLICY)
    assert summary["series"] == 2
    assert summary["domains"] == {"SYNTHETIC_RETURN_CHAIN": 2}
    assert summary["quality_status"] == "PARTIAL"


def test_execution_close_validates_raw_price() -> None:
    assert price_series.execution_close(code="600000", trade_date=date(2026, 1, 5), close=10.0) == 10.0
    with pytest.raises(Exception):
        price_series.execution_close(code="600000", trade_date=date(2026, 1, 5), close=0)
    with pytest.raises(Exception):
        price_series.execution_close(code="600000", trade_date=date(2026, 1, 5), close=-1)


def test_trade_sim_constructs_execution_bars_for_fills() -> None:
    day = date(2026, 1, 5)
    bars = {day: DailyBar(open=10.0, high=10.5, low=9.5, close=10.2, pct=2.0, amount=1e8, volume=1e6)}
    result = simulate(
        bars_by_code={"600000": bars},
        calendar=[day, day + timedelta(days=1)],
        signals=[Signal(code="600000", day=day)],
        config=SimConfig(horizon=1, signal_price_mode="RAW_APPROX"),
    )
    assert result.price_domain_quality == "RAW_APPROX"
    assert result.metrics["status"] == "PENDING_REVIEW"


def test_bars_struct_is_compatible_with_existing_container() -> None:
    bars = build_return_chain_bars(_records([10.0, 10.1]), "600000")
    assert isinstance(bars, Bars)
    assert bars.price_metadata["note"]
