"""双价格域：信号价（复权）与执行价（原始）的强类型隔离。

设计原则（M6.3）：

1. **执行价只用 raw**：成交、涨跌停、现金、持仓市值、费用 → `ExecutionBar`。
2. **信号价只用 adjusted**：MA、ATR、结构高低点、收益、波动 → `SignalBar`。
3. 复权因子缺失 / 非法 / 未验证时，`SignalBar` **构造失败**，不得静默退化为 raw。
4. 类型不共享 `close` 之类模糊字段，调用方无法「拿错一个价格域」。

⚠️ 当前数据现状：库内没有复权因子与公司行为表（见 `reports/trend_engine/m63/01-dual-price-contract.md`）。
因此生产数据上 `build_price_bar` 只会产出 `adjustment_status=UNKNOWN`，`to_signal_bar` 必失败。
本模块的公式仅在显式传入因子时使用，且 `method` 必须由调用方声明来源；未核验的因子不得传入。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Iterable, Literal

AdjustmentMethod = Literal["FORWARD", "BACKWARD", "NONE", "UNKNOWN"]
QualityStatus = Literal["OK", "PARTIAL", "UNKNOWN", "INVALID_DATA", "SUSPECT"]

ADJUSTMENT_OK = "OK"
ADJUSTMENT_UNKNOWN = "UNKNOWN"
ADJUSTMENT_INVALID = "INVALID_DATA"


class PriceDomainError(ValueError):
    """价格域混用或价格数据不可用于该域时抛出。"""


@dataclass(frozen=True, slots=True)
class PriceBar:
    code: str
    trade_date: date
    raw_open: Decimal
    raw_high: Decimal
    raw_low: Decimal
    raw_close: Decimal
    adjusted_open: Decimal | None
    adjusted_high: Decimal | None
    adjusted_low: Decimal | None
    adjusted_close: Decimal | None
    adj_factor: Decimal | None
    adjustment_method: AdjustmentMethod
    adjustment_reference_date: date | None
    adjustment_status: str
    source: str
    source_version: str
    available_at: datetime | None
    ingested_at: datetime | None
    corporate_action_revision_id: str | None
    quality_status: QualityStatus


@dataclass(frozen=True, slots=True)
class SignalBar:
    """只含复权价；构造成功即代表信号域可用。"""

    code: str
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    adj_factor: Decimal
    adjustment_method: AdjustmentMethod
    adjustment_reference_date: date | None
    quality_status: QualityStatus


@dataclass(frozen=True, slots=True)
class ExecutionBar:
    """只含原始价；成交与会计必须使用本类型。"""

    code: str
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    quality_status: QualityStatus


def _as_decimal(value: float | int | str | Decimal | None, field: str) -> Decimal:
    if value is None:
        raise PriceDomainError(f"{field} 缺失")
    try:
        result = Decimal(repr(float(value)))
    except (TypeError, ValueError) as exc:
        raise PriceDomainError(f"{field} 非法：{value!r}") from exc
    if not result.is_finite():
        raise PriceDomainError(f"{field} 非有限值：{value!r}")
    return result


def _validate_ohlc(open_: Decimal, high: Decimal, low: Decimal, close: Decimal) -> None:
    for name, value in (("open", open_), ("high", high), ("low", low), ("close", close)):
        if value <= 0:
            raise PriceDomainError(f"raw_{name} 必须为正数，收到 {value}")
    if high < low:
        raise PriceDomainError(f"high({high}) < low({low})")
    if not (low <= open_ <= high and low <= close <= high):
        raise PriceDomainError("open/close 必须落在 [low, high] 内")


def build_price_bar(
    *,
    code: str,
    trade_date: date,
    raw_open: float | Decimal,
    raw_high: float | Decimal,
    raw_low: float | Decimal,
    raw_close: float | Decimal,
    adj_factor: Decimal | None = None,
    adjustment_method: AdjustmentMethod = "UNKNOWN",
    adjustment_reference_date: date | None = None,
    source: str = "b1_research.stock_daily",
    source_version: str = "unknown",
    available_at: datetime | None = None,
    ingested_at: datetime | None = None,
    corporate_action_revision_id: str | None = None,
) -> PriceBar:
    """构建一根双价格域 bar；缺因子时 adjusted_* 为 None 且状态为 UNKNOWN。"""
    open_ = _as_decimal(raw_open, "raw_open")
    high = _as_decimal(raw_high, "raw_high")
    low = _as_decimal(raw_low, "raw_low")
    close = _as_decimal(raw_close, "raw_close")
    _validate_ohlc(open_, high, low, close)

    adjusted: tuple[Decimal | None, ...] = (None, None, None, None)
    status: str = ADJUSTMENT_UNKNOWN
    factor: Decimal | None = None
    method: AdjustmentMethod = adjustment_method

    if adj_factor is not None:
        factor = _as_decimal(adj_factor, "adj_factor")
        if factor <= 0:
            status = ADJUSTMENT_INVALID
            method = "UNKNOWN"
        elif adjustment_method in ("FORWARD", "BACKWARD"):
            adjusted = (open_ * factor, high * factor, low * factor, close * factor)
            status = ADJUSTMENT_OK
        else:
            status = ADJUSTMENT_UNKNOWN
            method = "UNKNOWN"

    quality: QualityStatus = "OK" if status == ADJUSTMENT_OK else "PARTIAL"
    if status == ADJUSTMENT_INVALID:
        quality = "INVALID_DATA"
    return PriceBar(
        code=code,
        trade_date=trade_date,
        raw_open=open_,
        raw_high=high,
        raw_low=low,
        raw_close=close,
        adjusted_open=adjusted[0],
        adjusted_high=adjusted[1],
        adjusted_low=adjusted[2],
        adjusted_close=adjusted[3],
        adj_factor=factor,
        adjustment_method=method,
        adjustment_reference_date=adjustment_reference_date,
        adjustment_status=status,
        source=source,
        source_version=source_version,
        available_at=available_at,
        ingested_at=ingested_at,
        corporate_action_revision_id=corporate_action_revision_id,
        quality_status=quality,
    )


def to_signal_bar(bar: PriceBar) -> SignalBar:
    """转信号域；因子缺失 / 非法 / 未声明方法时拒绝。"""
    if bar.adjustment_status != ADJUSTMENT_OK or bar.adjusted_close is None:
        raise PriceDomainError(
            f"{bar.code} {bar.trade_date} 信号价不可用：status={bar.adjustment_status}, method={bar.adjustment_method}"
        )
    assert bar.adjusted_open is not None and bar.adjusted_high is not None and bar.adjusted_low is not None
    return SignalBar(
        code=bar.code,
        trade_date=bar.trade_date,
        open=bar.adjusted_open,
        high=bar.adjusted_high,
        low=bar.adjusted_low,
        close=bar.adjusted_close,
        adj_factor=bar.adj_factor,  # type: ignore[arg-type]
        adjustment_method=bar.adjustment_method,
        adjustment_reference_date=bar.adjustment_reference_date,
        quality_status=bar.quality_status,
    )


def to_execution_bar(bar: PriceBar) -> ExecutionBar:
    """转执行域；只返回 raw，不受因子影响。"""
    if bar.quality_status == "INVALID_DATA":
        raise PriceDomainError(f"{bar.code} {bar.trade_date} raw 价格非法")
    return ExecutionBar(
        code=bar.code,
        trade_date=bar.trade_date,
        open=bar.raw_open,
        high=bar.raw_high,
        low=bar.raw_low,
        close=bar.raw_close,
        quality_status=bar.quality_status,
    )


def adjusted_series_is_continuous(
    previous_adjusted_close: Decimal | None, current_adjusted_close: Decimal | None, *, tolerance_pct: float = 0.5
) -> bool:
    """除权日核验：复权序列不应出现超过容差的跳变。"""
    if previous_adjusted_close is None or current_adjusted_close is None:
        return False
    if previous_adjusted_close <= 0:
        return False
    gap = abs(current_adjusted_close / previous_adjusted_close - 1) * 100
    return gap <= tolerance_pct


# ======================================================================
# M6.7.1：价格域元数据、策略与校验（生产消费者统一入口）
# ======================================================================


class PriceDomain(str, Enum):
    """价格语义。默认必须是 UNKNOWN，不得默认 RAW/QFQ。"""

    RAW = "RAW"
    VERIFIED_QFQ = "VERIFIED_QFQ"
    VERIFIED_HFQ = "VERIFIED_HFQ"
    SYNTHETIC_RETURN_CHAIN = "SYNTHETIC_RETURN_CHAIN"
    UNKNOWN = "UNKNOWN"


SYNTHETIC_DOMAIN = PriceDomain.SYNTHETIC_RETURN_CHAIN
VERIFIED_DOMAINS = frozenset({PriceDomain.VERIFIED_QFQ, PriceDomain.VERIFIED_HFQ})
_EXECUTION_FORBIDDEN = frozenset({PriceDomain.VERIFIED_QFQ, PriceDomain.VERIFIED_HFQ, PriceDomain.SYNTHETIC_RETURN_CHAIN})

FACTOR_FIELDS = (
    "factor_source",
    "factor_version",
    "factor_direction",
    "factor_base_date",
    "factor_cumulative_rule",
)


class PriceDomainViolation(PriceDomainError):
    """价格域或元数据不满足消费者要求。"""


@dataclass(frozen=True, slots=True)
class PriceSeriesMetadata:
    """一条价格序列的身份。缺失字段一律 None，不得用默认值伪造。"""

    price_domain: PriceDomain = PriceDomain.UNKNOWN
    adjustment_type: AdjustmentMethod = "UNKNOWN"
    factor_source: str | None = None
    factor_version: str | None = None
    factor_direction: str | None = None
    factor_base_date: date | None = None
    factor_effective_date: date | None = None
    factor_cumulative_rule: str | None = None
    data_revision: str | None = None
    quality_status: QualityStatus = "UNKNOWN"
    available_at: datetime | None = None
    ingested_at: datetime | None = None
    is_estimated: bool = False


@dataclass(frozen=True, slots=True)
class PriceDomainPolicy:
    """消费者声明：需要什么域、接受什么域、禁止什么组合。"""

    consumer: str
    required: PriceDomain | None = None
    accepted: frozenset[PriceDomain] = frozenset({PriceDomain.UNKNOWN})
    forbidden: frozenset[PriceDomain] = frozenset()
    missing_data_behavior: str = "REJECT"
    output_quality_status: str = "UNKNOWN"

    def __post_init__(self) -> None:
        if self.missing_data_behavior not in {"REJECT", "DEGRADE_WITH_STATUS"}:
            raise ValueError(f"未知缺失处理策略：{self.missing_data_behavior}")


EXECUTION_POLICY = PriceDomainPolicy(
    consumer="execution",
    required=PriceDomain.RAW,
    accepted=frozenset({PriceDomain.RAW}),
    forbidden=_EXECUTION_FORBIDDEN,
)
SIGNAL_POLICY = PriceDomainPolicy(
    consumer="signal",
    required=PriceDomain.VERIFIED_QFQ,
    accepted=frozenset({PriceDomain.VERIFIED_QFQ, PriceDomain.SYNTHETIC_RETURN_CHAIN}),
    forbidden=frozenset({PriceDomain.RAW}),
)
DISPLAY_POLICY = PriceDomainPolicy(
    consumer="display",
    accepted=frozenset(PriceDomain),
    forbidden=frozenset(),
    missing_data_behavior="DEGRADE_WITH_STATUS",
)


def validate_price_series(metadata: PriceSeriesMetadata) -> dict:
    """返回结构化校验结果；不抛异常，便于批量审计。"""
    flags: list[str] = []
    if not isinstance(metadata.price_domain, PriceDomain):
        flags.append("PRICE_DOMAIN_INVALID")
    if metadata.price_domain is PriceDomain.UNKNOWN:
        flags.append("PRICE_DOMAIN_UNKNOWN")
    if metadata.price_domain in VERIFIED_DOMAINS:
        if metadata.adjustment_type not in ("FORWARD", "BACKWARD"):
            flags.append("ADJUSTMENT_TYPE_MISSING")
        for name in FACTOR_FIELDS:
            if not getattr(metadata, name):
                flags.append(f"{name.upper()}_MISSING")
        if metadata.quality_status not in ("OK",):
            flags.append("QUALITY_NOT_OK")
    if metadata.price_domain is PriceDomain.RAW and metadata.adjustment_type not in ("NONE", "UNKNOWN"):
        flags.append("RAW_WITH_ADJUSTMENT_TYPE")
    if metadata.price_domain is PriceDomain.SYNTHETIC_RETURN_CHAIN and metadata.adjustment_type in ("FORWARD", "BACKWARD"):
        flags.append("SYNTHETIC_CLAIMS_ADJUSTED")
    return {
        "valid": not flags,
        "flags": flags,
        "price_domain": metadata.price_domain.value,
        "quality_status": "PARTIAL" if flags else metadata.quality_status,
    }


def require_price_domain(metadata: PriceSeriesMetadata, policy: PriceDomainPolicy) -> None:
    """消费者入口校验；不满足即抛 `PriceDomainViolation`。"""
    if metadata.price_domain in policy.forbidden:
        raise PriceDomainViolation(f"{policy.consumer} 禁止 {metadata.price_domain.value}")
    if policy.required is not None and metadata.price_domain is not policy.required:
        if metadata.price_domain not in policy.accepted:
            raise PriceDomainViolation(
                f"{policy.consumer} 需要 {policy.required.value}，收到 {metadata.price_domain.value}"
            )
    if metadata.price_domain is PriceDomain.UNKNOWN and policy.missing_data_behavior == "REJECT":
        raise PriceDomainViolation(f"{policy.consumer} 拒绝 UNKNOWN 价格域")


def assert_compatible_price_domains(domains: Iterable[PriceDomain]) -> None:
    """同一计算内不得混用不同价格域（UNKNOWN 视为不可比较）。"""
    unique = {domain for domain in domains}
    if PriceDomain.UNKNOWN in unique:
        raise PriceDomainViolation("存在 UNKNOWN 价格域，禁止参与比较")
    if len(unique) > 1:
        raise PriceDomainViolation(f"价格域混用：{sorted(item.value for item in unique)}")


def build_verified_adjusted_series(
    *,
    raw_prices: list[float],
    factor: float,
    metadata: PriceSeriesMetadata,
) -> list[float]:
    """只有在验证通过的前/后复权域下才允许构造；否则抛错。"""
    if metadata.price_domain not in VERIFIED_DOMAINS:
        raise PriceDomainViolation(
            f"拒绝构造正式复权序列：domain={metadata.price_domain.value}（只允许 VERIFIED_QFQ/HFQ）"
        )
    verdict = validate_price_series(metadata)
    if not verdict["valid"]:
        raise PriceDomainViolation(f"因子血缘不完整：{verdict['flags']}")
    if factor is None or factor <= 0:
        raise PriceDomainViolation("复权因子缺失或非正")
    return [price * factor for price in raw_prices]


def mark_synthetic_return_chain(metadata: PriceSeriesMetadata) -> PriceSeriesMetadata:
    """把序列显式标记为合成收益链，并清空一切复权声明。"""
    return PriceSeriesMetadata(
        price_domain=PriceDomain.SYNTHETIC_RETURN_CHAIN,
        adjustment_type="NONE",
        factor_source=None,
        factor_version=None,
        factor_direction=None,
        factor_base_date=None,
        factor_effective_date=None,
        factor_cumulative_rule=None,
        data_revision=metadata.data_revision,
        quality_status="PARTIAL",
        available_at=metadata.available_at,
        ingested_at=metadata.ingested_at,
        is_estimated=True,
    )


def describe_price_domain(metadata: PriceSeriesMetadata) -> dict[str, Any]:
    """供 API / 报告输出：不得把 UNKNOWN 或 synthetic 写成正式前复权。"""
    return {
        "price_domain": metadata.price_domain.value,
        "adjustment_type": metadata.adjustment_type,
        "display_label": {
            PriceDomain.RAW.value: "不复权",
            PriceDomain.VERIFIED_QFQ.value: "前复权（已验证）",
            PriceDomain.VERIFIED_HFQ.value: "后复权（已验证）",
            PriceDomain.SYNTHETIC_RETURN_CHAIN.value: "收益链合成（非正式复权）",
            PriceDomain.UNKNOWN.value: "价格口径未知",
        }[metadata.price_domain.value],
        "quality_status": metadata.quality_status,
        "is_estimated": metadata.is_estimated,
    }
