"""M6.7.1 B2：价格域模型、策略与校验测试。"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.trend_engine import pricing as p  # noqa: E402


def test_default_domain_is_unknown() -> None:
    meta = p.PriceSeriesMetadata()
    assert meta.price_domain is p.PriceDomain.UNKNOWN
    assert p.validate_price_series(meta)["flags"] == ["PRICE_DOMAIN_UNKNOWN"]


def test_verified_requires_full_factor_lineage() -> None:
    incomplete = p.PriceSeriesMetadata(
        price_domain=p.PriceDomain.VERIFIED_QFQ,
        adjustment_type="FORWARD",
        quality_status="OK",
    )
    flags = p.validate_price_series(incomplete)["flags"]
    assert "FACTOR_SOURCE_MISSING" in flags
    assert "FACTOR_BASE_DATE_MISSING" in flags

    complete = p.PriceSeriesMetadata(
        price_domain=p.PriceDomain.VERIFIED_QFQ,
        adjustment_type="FORWARD",
        factor_source="vendor",
        factor_version="v1",
        factor_direction="FORWARD",
        factor_base_date=date(2026, 6, 26),
        factor_cumulative_rule="PRODUCT",
        quality_status="OK",
    )
    assert p.validate_price_series(complete)["valid"] is True


def test_verified_series_construction_rejected_without_metadata() -> None:
    with pytest.raises(p.PriceDomainViolation):
        p.build_verified_adjusted_series(
            raw_prices=[10.0, 11.0],
            factor=2.0,
            metadata=p.PriceSeriesMetadata(price_domain=p.PriceDomain.SYNTHETIC_RETURN_CHAIN),
        )


def test_synthetic_cannot_claim_adjusted() -> None:
    meta = p.PriceSeriesMetadata(
        price_domain=p.PriceDomain.SYNTHETIC_RETURN_CHAIN,
        adjustment_type="FORWARD",
    )
    assert "SYNTHETIC_CLAIMS_ADJUSTED" in p.validate_price_series(meta)["flags"]


def test_execution_policy_forbids_adjusted_and_synthetic() -> None:
    for domain in (p.PriceDomain.VERIFIED_QFQ, p.PriceDomain.SYNTHETIC_RETURN_CHAIN):
        with pytest.raises(p.PriceDomainViolation):
            p.require_price_domain(p.PriceSeriesMetadata(price_domain=domain), p.EXECUTION_POLICY)
    p.require_price_domain(p.PriceSeriesMetadata(price_domain=p.PriceDomain.RAW), p.EXECUTION_POLICY)


def test_signal_policy_rejects_raw_and_unknown() -> None:
    with pytest.raises(p.PriceDomainViolation):
        p.require_price_domain(p.PriceSeriesMetadata(price_domain=p.PriceDomain.RAW), p.SIGNAL_POLICY)
    with pytest.raises(p.PriceDomainViolation):
        p.require_price_domain(p.PriceSeriesMetadata(price_domain=p.PriceDomain.UNKNOWN), p.SIGNAL_POLICY)
    p.require_price_domain(
        p.PriceSeriesMetadata(price_domain=p.PriceDomain.SYNTHETIC_RETURN_CHAIN), p.SIGNAL_POLICY
    )


def test_mixed_domains_in_one_calculation_rejected() -> None:
    with pytest.raises(p.PriceDomainViolation):
        p.assert_compatible_price_domains([p.PriceDomain.RAW, p.PriceDomain.VERIFIED_QFQ])
    with pytest.raises(p.PriceDomainViolation):
        p.assert_compatible_price_domains([p.PriceDomain.RAW, p.PriceDomain.UNKNOWN])
    p.assert_compatible_price_domains([p.PriceDomain.RAW, p.PriceDomain.RAW])


def test_synthetic_is_labelled_not_as_qfq() -> None:
    marked = p.mark_synthetic_return_chain(p.PriceSeriesMetadata(price_domain=p.PriceDomain.VERIFIED_QFQ))
    assert marked.price_domain is p.PriceDomain.SYNTHETIC_RETURN_CHAIN
    assert marked.factor_source is None
    assert marked.is_estimated is True
    label = p.describe_price_domain(marked)
    assert "前复权" not in label["display_label"].replace("非正式复权", "")


def test_raw_with_forward_adjustment_type_flagged() -> None:
    meta = p.PriceSeriesMetadata(price_domain=p.PriceDomain.RAW, adjustment_type="FORWARD")
    assert "RAW_WITH_ADJUSTMENT_TYPE" in p.validate_price_series(meta)["flags"]


def test_unknown_factor_semantics_and_ohlc_consistency() -> None:
    bar = p.build_price_bar(
        code="600000",
        trade_date=date(2026, 11, 13),
        raw_open=10.0,
        raw_high=10.5,
        raw_low=9.5,
        raw_close=10.2,
    )
    assert bar.adjustment_status == p.ADJUSTMENT_UNKNOWN
    assert bar.quality_status == "PARTIAL"
    with pytest.raises(p.PriceDomainError):
        p.to_signal_bar(bar)

    with pytest.raises(p.PriceDomainError):
        p.build_price_bar(
            code="600000",
            trade_date=date(2026, 11, 13),
            raw_open=10.0,
            raw_high=9.0,
            raw_low=10.5,
            raw_close=10.2,
        )

    invalid = p.build_price_bar(
        code="600000",
        trade_date=date(2026, 11, 13),
        raw_open=10.0,
        raw_high=10.5,
        raw_low=9.5,
        raw_close=10.2,
        adj_factor=0,
        adjustment_method="FORWARD",
    )
    assert invalid.adjustment_status == p.ADJUSTMENT_INVALID
    assert invalid.quality_status == "INVALID_DATA"


def test_verified_series_scales_uniformly_and_rejects_bad_factor() -> None:
    meta = p.PriceSeriesMetadata(
        price_domain=p.PriceDomain.VERIFIED_QFQ,
        adjustment_type="FORWARD",
        factor_source="vendor",
        factor_version="v1",
        factor_direction="FORWARD",
        factor_base_date=date(2026, 6, 26),
        factor_cumulative_rule="PRODUCT",
        quality_status="OK",
    )
    assert p.build_verified_adjusted_series(raw_prices=[10.0, 11.0], factor=1.1, metadata=meta) == [
        pytest.approx(11.0),
        pytest.approx(12.1),
    ]
    with pytest.raises(p.PriceDomainViolation):
        p.build_verified_adjusted_series(raw_prices=[10.0], factor=0, metadata=meta)

