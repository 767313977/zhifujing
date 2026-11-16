"""M6.7.1 B4：双价格域契约接入生产消费者的回归测试。

只验证契约边界（价格域声明、拒绝路径、质量状态），不改动任何指标公式。
"""

from __future__ import annotations

import pytest

from app.services.patterns import build_return_chain_bars
from app.services.trend_engine.pricing import (
    DISPLAY_POLICY,
    EXECUTION_POLICY,
    SIGNAL_POLICY,
    PriceDomain,
    PriceDomainViolation,
    PriceSeriesMetadata,
    assert_compatible_price_domains,
    describe_price_domain,
    require_price_domain,
    validate_price_series,
)
from app.services.trend_engine.trade_sim import SimConfig, simulate


def _bar(date: str, close: float, pct: float = 0.0) -> dict:
    return {
        "date": date,
        "open": close,
        "high": close,
        "low": close,
        "close": close,
        "volume": 1000.0,
        "amount": 1000.0 * close,
        "pct_chg": pct,
    }


def test_pattern_bars_are_synthetic_and_not_execution_usable() -> None:
    bars = build_return_chain_bars([_bar("2026-01-05", 10.0), _bar("2026-01-06", 10.5, 5.0)], code="600000")
    assert bars.price_domain == "SYNTHETIC_RETURN_CHAIN"
    assert bars.price_metadata["is_estimated"] is True

    metadata = PriceSeriesMetadata(price_domain=PriceDomain(bars.price_domain))
    with pytest.raises(PriceDomainViolation):
        require_price_domain(metadata, EXECUTION_POLICY)
    # 信号/展示侧允许合成链，但必须带降级状态
    require_price_domain(metadata, SIGNAL_POLICY)
    require_price_domain(metadata, DISPLAY_POLICY)
    assert validate_price_series(metadata)["price_domain"] == "SYNTHETIC_RETURN_CHAIN"


def test_trade_sim_rejects_undeclared_signal_price_mode() -> None:
    with pytest.raises(Exception) as excinfo:
        simulate(bars_by_code={}, calendar=[], signals=[])
    assert "信号价域" in str(excinfo.value)


def test_trade_sim_requires_signal_bars_for_adjusted_mode() -> None:
    with pytest.raises(Exception) as excinfo:
        simulate(
            bars_by_code={},
            calendar=[],
            signals=[],
            config=SimConfig(signal_price_mode="ADJUSTED"),
        )
    assert "signal_bars" in str(excinfo.value)


def test_trade_sim_marks_raw_approx_as_pending_review() -> None:
    result = simulate(
        bars_by_code={},
        calendar=[],
        signals=[],
        config=SimConfig(signal_price_mode="RAW_APPROX"),
    )
    assert result.price_domain_quality == "RAW_APPROX"
    assert result.metrics["status"] == "PENDING_REVIEW"


def test_execution_and_signal_domains_cannot_mix_in_one_calculation() -> None:
    with pytest.raises(PriceDomainViolation):
        assert_compatible_price_domains([PriceDomain.RAW, PriceDomain.SYNTHETIC_RETURN_CHAIN])
    with pytest.raises(PriceDomainViolation):
        assert_compatible_price_domains([PriceDomain.RAW, PriceDomain.UNKNOWN])


def test_display_label_never_calls_synthetic_qfq() -> None:
    label = describe_price_domain(PriceSeriesMetadata(price_domain=PriceDomain.SYNTHETIC_RETURN_CHAIN))
    assert "前复权" not in label["display_label"]
    unknown = describe_price_domain(PriceSeriesMetadata())
    assert unknown["price_domain"] == "UNKNOWN"
    assert "前复权" not in unknown["display_label"]
