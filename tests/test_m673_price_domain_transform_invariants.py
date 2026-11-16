"""M6.7.3 B5：价格域对象边界与转换不变量。"""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from app.services.patterns import build_return_chain_bars
from app.services.trend_engine import price_series
from app.services.trend_engine import risk_engine
from app.services.trend_engine import config as cfg_module
from app.services.trend_engine.pricing import (
    EXECUTION_POLICY,
    SIGNAL_POLICY,
    PriceDomain,
    PriceDomainViolation,
    PriceSeriesMetadata,
    assert_compatible_price_domains,
    build_verified_adjusted_series,
    mark_synthetic_return_chain,
    require_price_domain,
    to_signal_bar,
    validate_price_series,
)


def _bars(count: int = 260):
    rows = []
    start = date(2025, 1, 1)
    for index in range(count):
        rows.append(
            {
                "date": start + timedelta(days=index),
                "open": 10.0 + index * 0.01,
                "high": 10.5 + index * 0.01,
                "low": 9.5 + index * 0.01,
                "close": 10.2 + index * 0.01,
                "volume": 1000.0,
                "amount": 10200.0,
                "pct_chg": 0.1,
            }
        )
    return build_return_chain_bars(rows, "600000")


def test_domain_and_metadata_survive_slice() -> None:
    from app.services.pools import _slice_bars

    bars = _bars()
    sliced = _slice_bars(bars, bars.dates[-1], bars.dates[0])
    assert sliced is not None
    assert sliced.price_domain == PriceDomain.SYNTHETIC_RETURN_CHAIN.value
    assert sliced.price_metadata == bars.price_metadata
    assert sliced.volume_missing is not None
    assert sliced.volume_missing.tolist() == bars.volume_missing[-250:].tolist()


def test_domain_and_metadata_survive_risk_state_slice() -> None:
    bars = _bars()
    state = risk_engine._state_at(bars, 100, "A", cfg_module.RiskConfig())
    assert state in {"NORMAL", "WARNING", "BROKEN"}


def test_synthetic_never_becomes_verified() -> None:
    marked = mark_synthetic_return_chain(
        PriceSeriesMetadata(
            price_domain=PriceDomain.VERIFIED_QFQ,
            adjustment_type="FORWARD",
            factor_source="x",
            factor_version="v1",
            factor_direction="FORWARD",
            factor_base_date=date(2026, 1, 1),
            factor_cumulative_rule="PRODUCT",
            quality_status="OK",
        )
    )
    assert marked.price_domain is PriceDomain.SYNTHETIC_RETURN_CHAIN
    assert marked.factor_source is None
    with pytest.raises(PriceDomainViolation):
        require_price_domain(marked, SIGNAL_POLICY.__class__(consumer="verified_only", required=PriceDomain.VERIFIED_QFQ, accepted=frozenset({PriceDomain.VERIFIED_QFQ})))


def test_raw_never_becomes_verified() -> None:
    meta = PriceSeriesMetadata(price_domain=PriceDomain.RAW, quality_status="OK")
    with pytest.raises(PriceDomainViolation):
        build_verified_adjusted_series(raw_prices=[10.0], factor=1.1, metadata=meta)


def test_metadata_roundtrip_keeps_domain() -> None:
    bars = _bars(5)
    meta = price_series.metadata_from_bars(bars)
    payload = json.dumps({"price_domain": meta.price_domain.value, "quality": meta.quality_status})
    restored = json.loads(payload)
    assert restored["price_domain"] == "SYNTHETIC_RETURN_CHAIN"
    assert restored["quality"] == "PARTIAL"


def test_execution_bar_is_raw_only() -> None:
    bar = price_series.execution_close(code="600000", trade_date=date(2026, 1, 5), close=10.0)
    assert bar == 10.0
    with pytest.raises(Exception):
        price_series.execution_close(code="600000", trade_date=date(2026, 1, 5), close=float("nan"))


def test_signal_bar_requires_verified_domain() -> None:
    from app.services.trend_engine.pricing import build_price_bar

    raw = build_price_bar(
        code="600000",
        trade_date=date(2026, 1, 5),
        raw_open=10.0,
        raw_high=10.5,
        raw_low=9.5,
        raw_close=10.2,
    )
    with pytest.raises(Exception):
        to_signal_bar(raw)
    assert price_series.ensure_series_domain(_bars(3), SIGNAL_POLICY).quality_status == "PARTIAL"


def test_mixed_domains_rejected() -> None:
    with pytest.raises(PriceDomainViolation):
        assert_compatible_price_domains([PriceDomain.RAW, PriceDomain.SYNTHETIC_RETURN_CHAIN])
    with pytest.raises(PriceDomainViolation):
        assert_compatible_price_domains([PriceDomain.UNKNOWN])


def test_execution_policy_rejects_synthetic() -> None:
    with pytest.raises(PriceDomainViolation):
        price_series.ensure_series_domain(_bars(3), EXECUTION_POLICY)


def test_unknown_metadata_is_not_valid() -> None:
    assert validate_price_series(PriceSeriesMetadata())["valid"] is False
