"""M6.7.4 B7：PriceBar / SignalBar 的证据门槛工厂。

M6.7.3 明确 `PriceBar/SignalBar` 尚未构造，等待真实复权因子。本模块只定义
**证据门槛**与拒绝规则，不调用供应商、不生成任何因子：

- 只有方向、基准日、算法版本、公司行为覆盖、known_at、供应商/数据集身份、
  数据修订全部齐备且校验通过，才能构造 `VERIFIED_QFQ/VERIFIED_HFQ`；
- 合成收益链（`SYNTHETIC_RETURN_CHAIN`）永不升级；
- `RAW` 不得伪装成复权价；执行价只能来自 raw；
- fixture 证据只能用于测试工厂规则，不能被当作真实数据验证。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.services.trend_engine.pricing import (
    ADJUSTMENT_OK,
    EXECUTION_POLICY,
    PriceDomain,
    PriceSeriesMetadata,
    SignalBar,
    build_price_bar,
    require_price_domain,
    to_execution_bar,
    to_signal_bar,
    validate_price_series,
)

VALID_DIRECTIONS = {"FORWARD", "BACKWARD"}
DIRECTION_TO_DOMAIN = {"FORWARD": "VERIFIED_QFQ", "BACKWARD": "VERIFIED_HFQ"}
COMPLETE_COVERAGE = "COMPLETE"
SOURCE_KINDS = {"PROVIDER", "FIXTURE"}


class AdjustmentEvidenceError(ValueError):
    """复权证据缺失/矛盾/不可用于正式对象。"""


@dataclass(frozen=True, slots=True)
class AdjustmentEvidence:
    """一根 K 线的复权证据。所有字段都是**显式**的，禁止默认猜测。"""

    source_kind: str
    factor_source: str | None
    factor_version: str | None
    factor_direction: str | None
    factor_base_date: date | None
    factor_algorithm: str | None
    factor_cumulative_rule: str | None
    corporate_action_coverage: str | None
    known_at: datetime | None
    effective_date: date | None
    provider_id: str | None
    dataset_id: str | None
    data_revision: str | None
    price_domain: str = "UNKNOWN"
    is_synthetic: bool = False


def verify_adjustment_evidence(
    evidence: AdjustmentEvidence, *, allow_fixture: bool = False
) -> dict:
    """结构化校验；返回 flags，不抛异常（门禁由 builder 抛）。"""
    flags: list[str] = []
    if evidence.source_kind not in SOURCE_KINDS:
        flags.append("SOURCE_KIND_UNKNOWN")
    if evidence.source_kind == "FIXTURE" and not allow_fixture:
        flags.append("FIXTURE_NOT_REAL_DATA")
    if evidence.is_synthetic:
        flags.append("SYNTHETIC_CANNOT_UPGRADE")
    if evidence.price_domain == PriceDomain.SYNTHETIC_RETURN_CHAIN.value:
        flags.append("SYNTHETIC_DOMAIN_CANNOT_UPGRADE")
    if evidence.price_domain not in {
        PriceDomain.VERIFIED_QFQ.value,
        PriceDomain.VERIFIED_HFQ.value,
    }:
        flags.append("PRICE_DOMAIN_NOT_VERIFIED")
    if evidence.factor_direction not in VALID_DIRECTIONS:
        flags.append("FACTOR_DIRECTION_MISSING_OR_UNKNOWN")
    if (
        evidence.factor_direction in VALID_DIRECTIONS
        and evidence.price_domain != DIRECTION_TO_DOMAIN[evidence.factor_direction]
    ):
        flags.append("DIRECTION_DOMAIN_MISMATCH")
    if evidence.factor_base_date is None:
        flags.append("FACTOR_BASE_DATE_MISSING")
    if not evidence.factor_version:
        flags.append("FACTOR_VERSION_MISSING")
    if not evidence.factor_algorithm:
        flags.append("FACTOR_ALGORITHM_MISSING")
    if not evidence.factor_source:
        flags.append("FACTOR_SOURCE_MISSING")
    if not evidence.factor_cumulative_rule:
        flags.append("FACTOR_CUMULATIVE_RULE_MISSING")
    if evidence.corporate_action_coverage != COMPLETE_COVERAGE:
        flags.append("CORPORATE_ACTION_COVERAGE_INCOMPLETE")
    if evidence.known_at is None:
        flags.append("KNOWN_AT_MISSING")
    if evidence.effective_date is None:
        flags.append("EFFECTIVE_DATE_MISSING")
    if not evidence.provider_id:
        flags.append("PROVIDER_ID_MISSING")
    if not evidence.dataset_id:
        flags.append("DATASET_ID_MISSING")
    if not evidence.data_revision:
        flags.append("DATA_REVISION_MISSING")
    return {
        "valid": not flags,
        "flags": flags,
        "verified_domain": evidence.price_domain if not flags else None,
        "fixture": evidence.source_kind == "FIXTURE",
    }


def evidence_to_metadata(evidence: AdjustmentEvidence) -> PriceSeriesMetadata:
    """把证据转成价格域元数据；不完整证据不允许调用。"""
    verdict = verify_adjustment_evidence(evidence, allow_fixture=True)
    if not verdict["valid"]:
        raise AdjustmentEvidenceError(f"复权证据不完整：{verdict['flags']}")
    domain = PriceDomain(evidence.price_domain)
    metadata = PriceSeriesMetadata(
        price_domain=domain,
        adjustment_type=evidence.factor_direction,  # type: ignore[arg-type]
        factor_source=evidence.factor_source,
        factor_version=evidence.factor_version,
        factor_direction=evidence.factor_direction,
        factor_base_date=evidence.factor_base_date,
        factor_effective_date=evidence.effective_date,
        factor_cumulative_rule=evidence.factor_cumulative_rule,
        data_revision=evidence.data_revision,
        quality_status="OK",
        available_at=evidence.known_at,
    )
    series_verdict = validate_price_series(metadata)
    if not series_verdict["valid"]:
        raise AdjustmentEvidenceError(f"价格域元数据校验失败：{series_verdict['flags']}")
    return metadata


def build_verified_signal_bar(
    *,
    code: str,
    trade_date: date,
    raw_open: float | Decimal,
    raw_high: float | Decimal,
    raw_low: float | Decimal,
    raw_close: float | Decimal,
    factor: float | Decimal,
    evidence: AdjustmentEvidence,
    allow_fixture: bool = False,
) -> tuple[SignalBar, PriceSeriesMetadata]:
    """构造正式信号价 bar；证据不完整/仅 fixture → 抛错。"""
    verdict = verify_adjustment_evidence(evidence, allow_fixture=allow_fixture)
    if not verdict["valid"]:
        raise AdjustmentEvidenceError(f"拒绝构造正式复权价：{verdict['flags']}")
    metadata = evidence_to_metadata(evidence)
    try:
        factor_decimal = Decimal(repr(float(factor)))
    except (TypeError, ValueError) as exc:
        raise AdjustmentEvidenceError(f"复权因子非法：{factor!r}") from exc
    if not factor_decimal.is_finite() or factor_decimal <= 0:
        raise AdjustmentEvidenceError("复权因子必须为正的有限值")
    bar = build_price_bar(
        code=code,
        trade_date=trade_date,
        raw_open=raw_open,
        raw_high=raw_high,
        raw_low=raw_low,
        raw_close=raw_close,
        adj_factor=factor_decimal,
        adjustment_method=evidence.factor_direction,  # type: ignore[arg-type]
        adjustment_reference_date=evidence.factor_base_date,
        source=evidence.dataset_id or "UNKNOWN",
        source_version=evidence.factor_version or "UNKNOWN",
        available_at=evidence.known_at,
    )
    if bar.adjustment_status != ADJUSTMENT_OK:
        raise AdjustmentEvidenceError(f"复权构造失败：{bar.adjustment_status}")
    signal = to_signal_bar(bar)
    if signal.quality_status != "OK":
        raise AdjustmentEvidenceError(f"信号价质量不合格：{signal.quality_status}")
    return signal, metadata


def execution_close_from_raw(
    *,
    code: str,
    trade_date: date,
    raw_open: float | Decimal,
    raw_high: float | Decimal,
    raw_low: float | Decimal,
    raw_close: float | Decimal,
    factor: float | Decimal | None = None,
    evidence: AdjustmentEvidence | None = None,
) -> Decimal:
    """执行价只取 raw；传入因子也不会改变成交价（防止「执行价用复权」）。"""
    bar = build_price_bar(
        code=code,
        trade_date=trade_date,
        raw_open=raw_open,
        raw_high=raw_high,
        raw_low=raw_low,
        raw_close=raw_close,
        adj_factor=None,
        adjustment_method="NONE",
    )
    execution = to_execution_bar(bar)
    # 防御：任何复权域都不得进入执行价（此处仅做断言，不使用 factor）
    require_price_domain(
        PriceSeriesMetadata(
            price_domain=PriceDomain.RAW,
            adjustment_type="NONE",
            quality_status="OK",
        ),
        EXECUTION_POLICY,
    )
    return execution.close
