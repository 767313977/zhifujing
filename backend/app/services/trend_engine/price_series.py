"""M6.7.2 B2：生产价格序列接线。

把 `patterns.Bars`（当前唯一生产 K 线容器）与 `pricing` 的价格域契约连接起来：

- `metadata_from_bars`：从 `Bars.price_domain/price_metadata` 还原 `PriceSeriesMetadata`；
- `ensure_series_domain`：在真实消费者入口执行策略校验（失败即抛）；
- `summarize_bars_domains`：批量校验一组 Bars，返回域计数与最差质量；
- `execution_close`：用 raw 收盘价构造 `ExecutionBar`（执行价域的显式对象）。

本模块不改变任何指标公式，也不构造 `VERIFIED_QFQ/HFQ`。
"""

from __future__ import annotations

from datetime import date

from app.services.trend_engine.pricing import (
    PriceDomain,
    PriceDomainPolicy,
    PriceSeriesMetadata,
    QualityStatus,
    build_price_bar,
    require_price_domain,
    to_execution_bar,
    validate_price_series,
)


class PriceSeriesContractError(ValueError):
    """Bars 缺少价格域元数据或声明自相矛盾。"""


_QUALITY_RANK = {
    "VERIFIED": 5,
    "OK": 4,
    "PARTIAL": 3,
    "SYNTHETIC": 2,
    "UNKNOWN": 1,
    "INVALID_DATA": 0,
    "CONFLICT": 0,
}


def metadata_from_bars(bars) -> PriceSeriesMetadata:
    """从 Bars 读取价格域身份。缺失时返回 UNKNOWN，不猜测。"""
    raw_domain = getattr(bars, "price_domain", None) or PriceDomain.UNKNOWN.value
    try:
        domain = PriceDomain(raw_domain)
    except ValueError:
        domain = PriceDomain.UNKNOWN
    raw_meta = getattr(bars, "price_metadata", None) or {}
    quality = raw_meta.get("quality_status") or "UNKNOWN"
    adjustment = raw_meta.get("adjustment_type") or "UNKNOWN"
    return PriceSeriesMetadata(
        price_domain=domain,
        adjustment_type=adjustment,
        quality_status=quality,
        is_estimated=bool(raw_meta.get("is_estimated", False)),
    )


def ensure_series_domain(bars, policy: PriceDomainPolicy) -> PriceSeriesMetadata:
    """消费者入口：策略不满足或元数据自相矛盾时抛错（fail closed）。"""
    metadata = metadata_from_bars(bars)
    require_price_domain(metadata, policy)
    verdict = validate_price_series(metadata)
    if "SYNTHETIC_CLAIMS_ADJUSTED" in verdict["flags"]:
        raise PriceSeriesContractError("合成收益链不得声明前/后复权")
    if "PRICE_DOMAIN_INVALID" in verdict["flags"]:
        raise PriceSeriesContractError(f"价格域非法：{metadata.price_domain}")
    return metadata


def summarize_bars_domains(
    bars_by_code: dict,
    policy: PriceDomainPolicy,
) -> dict:
    """批量校验并汇总；任一条不满足策略即抛错。"""
    domains: dict[str, int] = {}
    worst: QualityStatus = "VERIFIED"
    for bars in bars_by_code.values():
        metadata = ensure_series_domain(bars, policy)
        key = metadata.price_domain.value
        domains[key] = domains.get(key, 0) + 1
        if _QUALITY_RANK.get(metadata.quality_status, 0) < _QUALITY_RANK.get(worst, 5):
            worst = metadata.quality_status
    return {
        "series": len(bars_by_code),
        "domains": domains,
        "quality_status": worst if bars_by_code else "UNKNOWN",
        "policy_consumer": policy.consumer,
    }


def execution_close(
    *,
    code: str,
    trade_date: date,
    close: float,
    source: str = "stock_daily",
) -> float:
    """把成交价显式声明为 RAW 执行域；非法价格直接抛错。"""
    bar = build_price_bar(
        code=code,
        trade_date=trade_date,
        raw_open=close,
        raw_high=close,
        raw_low=close,
        raw_close=close,
        source=source,
    )
    return float(to_execution_bar(bar).close)
