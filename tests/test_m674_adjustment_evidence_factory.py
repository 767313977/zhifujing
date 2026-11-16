"""M6.7.4 B7：PriceBar / SignalBar 证据门槛工厂（只用 synthetic fixture 测规则）。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone

import pytest

from app.services.trend_engine import adjustment_evidence as ae


def _evidence(**overrides) -> ae.AdjustmentEvidence:
    base = ae.AdjustmentEvidence(
        source_kind="PROVIDER",
        factor_source="fixture_source",
        factor_version="v1",
        factor_direction="FORWARD",
        factor_base_date=date(2026, 11, 1),
        factor_algorithm="ratio-v1",
        factor_cumulative_rule="MULTIPLICATIVE",
        corporate_action_coverage="COMPLETE",
        known_at=datetime(2026, 10, 31, 12, 0, tzinfo=timezone.utc),
        effective_date=date(2026, 11, 1),
        provider_id="fixture_provider",
        dataset_id="fixture_dataset",
        data_revision="rev-1",
        price_domain="VERIFIED_QFQ",
    )
    return replace(base, **overrides)


def _build(evidence: ae.AdjustmentEvidence, *, allow_fixture: bool = False, factor: float = 1.25):
    return ae.build_verified_signal_bar(
        code="600000",
        trade_date=date(2026, 11, 2),
        raw_open=10.0,
        raw_high=10.5,
        raw_low=9.5,
        raw_close=10.2,
        factor=factor,
        evidence=evidence,
        allow_fixture=allow_fixture,
    )


def test_complete_provider_evidence_builds_verified_signal_bar() -> None:
    signal, metadata = _build(_evidence())
    assert signal.close == pytest.approx(10.2 * 1.25)
    assert signal.high == pytest.approx(10.5 * 1.25)
    assert metadata.price_domain.value == "VERIFIED_QFQ"
    assert metadata.factor_version == "v1"
    assert metadata.factor_base_date == date(2026, 11, 1)


def test_missing_factor_direction_is_rejected() -> None:
    verdict = ae.verify_adjustment_evidence(_evidence(factor_direction=None))
    assert verdict["valid"] is False
    assert "FACTOR_DIRECTION_MISSING_OR_UNKNOWN" in verdict["flags"]
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(_evidence(factor_direction=None))


def test_missing_base_date_is_rejected() -> None:
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(_evidence(factor_base_date=None))


def test_incomplete_corporate_action_coverage_is_rejected() -> None:
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(_evidence(corporate_action_coverage="PARTIAL"))


def test_missing_known_at_is_rejected() -> None:
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(_evidence(known_at=None))


def test_missing_identity_is_rejected() -> None:
    for field in ("provider_id", "dataset_id", "data_revision", "factor_version"):
        with pytest.raises(ae.AdjustmentEvidenceError):
            _build(_evidence(**{field: None}))


def test_direction_and_domain_must_agree() -> None:
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(_evidence(factor_direction="BACKWARD", price_domain="VERIFIED_QFQ"))
    signal, metadata = _build(_evidence(factor_direction="BACKWARD", price_domain="VERIFIED_HFQ"))
    assert metadata.adjustment_type == "BACKWARD"
    assert signal.close == pytest.approx(10.2 * 1.25)


def test_synthetic_cannot_upgrade() -> None:
    verdict = ae.verify_adjustment_evidence(_evidence(is_synthetic=True))
    assert "SYNTHETIC_CANNOT_UPGRADE" in verdict["flags"]
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(_evidence(is_synthetic=True))

    verdict = ae.verify_adjustment_evidence(
        _evidence(price_domain="SYNTHETIC_RETURN_CHAIN")
    )
    assert "SYNTHETIC_DOMAIN_CANNOT_UPGRADE" in verdict["flags"]


def test_raw_cannot_pretend_adjusted() -> None:
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(_evidence(price_domain="RAW"))


def test_fixture_evidence_cannot_be_production_verified() -> None:
    fixture = _evidence(source_kind="FIXTURE")
    verdict = ae.verify_adjustment_evidence(fixture)
    assert "FIXTURE_NOT_REAL_DATA" in verdict["flags"]
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(fixture)
    # 只用于测试工厂规则时允许，并明确标记 fixture
    signal, metadata = _build(fixture, allow_fixture=True)
    assert signal.close == pytest.approx(10.2 * 1.25)
    assert ae.verify_adjustment_evidence(fixture, allow_fixture=True)["fixture"] is True


def test_non_positive_factor_is_rejected() -> None:
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(_evidence(), factor=0.0)
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(_evidence(), factor=-1.0)


def test_execution_price_never_uses_adjusted_factor() -> None:
    execution = ae.execution_close_from_raw(
        code="600000",
        trade_date=date(2026, 11, 2),
        raw_open=10.0,
        raw_high=10.5,
        raw_low=9.5,
        raw_close=10.2,
        factor=1.25,
        evidence=_evidence(),
    )
    assert float(execution) == pytest.approx(10.2)


def test_unknown_domain_is_rejected() -> None:
    with pytest.raises(ae.AdjustmentEvidenceError):
        _build(_evidence(price_domain="UNKNOWN"))
