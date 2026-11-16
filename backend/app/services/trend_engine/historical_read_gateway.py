"""M6.7.5 B4/B5：历史读取策略网关（内部服务层，不改变公开 API）。

目标：把「端点声明的日期参数」「底层真实数据能力」「PIT/版本证据」三者对齐。

- `CURRENT_SNAPSHOT_ONLY`：只读当前；传历史日期时**不静默冒充**，记录
  `HISTORICAL_QUERY_UNSUPPORTED`；
- `HISTORICAL_RAW_DISPLAY`：允许历史原始行展示，但明确非 PIT、不得正式出报告；
- `HISTORICAL_PIT_DISPLAY`：必须有 known_at / revision / price domain / 时区；
- `EXPLORATORY_HISTORICAL`：可读，但只能探索；
- `FORMAL_RESEARCH`：转交 M6.7.4 eligibility 守卫；
- `UNKNOWN_UNVERIFIED`：fail closed。

本模块纯函数；API 路由通过 shadow 调用，不改变响应。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum

from app.services.trend_engine.time_semantics import (
    AsOfPrecision,
    TimeSemanticsError,
    parse_aware,
)

STATUS_ALLOWED = "ALLOWED"
STATUS_ALLOWED_DEGRADED = "ALLOWED_DEGRADED"
STATUS_BLOCKED = "BLOCKED"
STATUS_UNKNOWN = "UNKNOWN_UNVERIFIED"


class QueryMode(str, Enum):
    CURRENT_SNAPSHOT_ONLY = "CURRENT_SNAPSHOT_ONLY"
    HISTORICAL_RAW_DISPLAY = "HISTORICAL_RAW_DISPLAY"
    HISTORICAL_PIT_DISPLAY = "HISTORICAL_PIT_DISPLAY"
    EXPLORATORY_HISTORICAL = "EXPLORATORY_HISTORICAL"
    FORMAL_RESEARCH = "FORMAL_RESEARCH"
    UNKNOWN_UNVERIFIED = "UNKNOWN_UNVERIFIED"


class ReadNotAllowed(RuntimeError):
    """内部策略拒绝；API 层可继续沿用既有兼容错误，不得假装成功。"""


@dataclass(frozen=True)
class HistoricalReadContext:
    endpoint_id: str
    query_mode: QueryMode | str
    as_of: date | None = None
    as_of_precision: AsOfPrecision | None = None
    known_at: datetime | None = None
    data_revision: str | None = None
    price_domain: str | None = None
    pit_policy_version: str | None = None
    universe_revision: str | None = None
    requested_coverage: str | None = None
    timezone_name: str = "Asia/Shanghai"
    caller_purpose: str = "display"
    eligibility: dict | None = None
    extra: dict = field(default_factory=dict)


@dataclass(frozen=True)
class PolicyDecision:
    endpoint_id: str
    mode: str
    status: str
    allowed: bool
    formal_report_allowed: bool
    pit_verified: bool
    diagnostics: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {
            "endpoint_id": self.endpoint_id,
            "mode": self.mode,
            "status": self.status,
            "allowed": self.allowed,
            "formal_report_allowed": self.formal_report_allowed,
            "pit_verified": self.pit_verified,
            "diagnostics": list(self.diagnostics),
            "reasons": list(self.reasons),
        }


#: endpoint_id → 分类。B2 盘点后由 `register_inventory` 批量写入。
ENDPOINT_POLICY: dict[str, QueryMode] = {}


def register_endpoint(endpoint_id: str, mode: QueryMode | str) -> None:
    ENDPOINT_POLICY[endpoint_id] = QueryMode(mode)


def register_inventory(rows: list[dict]) -> int:
    """从 B2 清单批量注册；返回注册数量。"""
    for row in rows:
        classification = row.get("target_classification") or row.get("current_classification")
        try:
            mode = QueryMode(classification)
        except ValueError:
            mode = QueryMode.UNKNOWN_UNVERIFIED
        register_endpoint(row["endpoint_id"], mode)
    return len(rows)


def policy_for(endpoint_id: str) -> QueryMode:
    return ENDPOINT_POLICY.get(endpoint_id, QueryMode.UNKNOWN_UNVERIFIED)


def _parse_known(value) -> datetime | None:
    if value is None:
        return None
    return parse_aware(value, field_name="known_at")


def evaluate_policy(context: HistoricalReadContext) -> PolicyDecision:
    """核心策略判定；不做 I/O。"""
    try:
        mode = QueryMode(context.query_mode)
    except ValueError:
        return PolicyDecision(
            endpoint_id=context.endpoint_id,
            mode=str(context.query_mode),
            status=STATUS_UNKNOWN,
            allowed=False,
            formal_report_allowed=False,
            pit_verified=False,
            reasons=("UNKNOWN_QUERY_MODE",),
        )

    diagnostics: list[str] = []
    reasons: list[str] = []

    try:
        known_at = _parse_known(context.known_at)
    except TimeSemanticsError:
        return PolicyDecision(
            endpoint_id=context.endpoint_id,
            mode=mode.value,
            status=STATUS_BLOCKED,
            allowed=False,
            formal_report_allowed=False,
            pit_verified=False,
            reasons=("KNOWN_AT_NAIVE_OR_INVALID",),
        )

    if context.as_of is not None and context.as_of_precision is None:
        reasons.append("AS_OF_PRECISION_MISSING")
    if context.as_of is not None and known_at is not None and known_at.date() > context.as_of:
        reasons.append("KNOWN_AFTER_AS_OF")
    if not context.timezone_name:
        reasons.append("TIMEZONE_MISSING")

    if mode is QueryMode.CURRENT_SNAPSHOT_ONLY:
        if context.as_of is not None:
            diagnostics.append("HISTORICAL_QUERY_UNSUPPORTED")
        return PolicyDecision(
            endpoint_id=context.endpoint_id,
            mode=mode.value,
            status=STATUS_ALLOWED_DEGRADED if diagnostics else STATUS_ALLOWED,
            allowed=True,
            formal_report_allowed=False,
            pit_verified=False,
            diagnostics=tuple(diagnostics),
            reasons=tuple(reasons),
        )

    if mode is QueryMode.HISTORICAL_RAW_DISPLAY:
        if context.as_of is None:
            return PolicyDecision(
                endpoint_id=context.endpoint_id,
                mode=mode.value,
                status=STATUS_BLOCKED,
                allowed=False,
                formal_report_allowed=False,
                pit_verified=False,
                reasons=tuple(reasons + ["HISTORICAL_MODE_WITHOUT_AS_OF"]),
            )
        return PolicyDecision(
            endpoint_id=context.endpoint_id,
            mode=mode.value,
            status=STATUS_ALLOWED if not reasons else STATUS_BLOCKED,
            allowed=not reasons,
            formal_report_allowed=False,
            pit_verified=False,
            diagnostics=("NON_PIT_RAW_HISTORY",),
            reasons=tuple(reasons),
        )

    if mode is QueryMode.HISTORICAL_PIT_DISPLAY:
        for name, value in (
            ("KNOWN_AT_REQUIRED", known_at),
            ("DATA_REVISION_REQUIRED", context.data_revision),
            ("PRICE_DOMAIN_REQUIRED", context.price_domain),
            ("PIT_POLICY_REQUIRED", context.pit_policy_version),
            ("AS_OF_REQUIRED", context.as_of),
        ):
            if not value:
                reasons.append(name)
        if context.price_domain in {"UNKNOWN", "SYNTHETIC_RETURN_CHAIN"}:
            reasons.append("PRICE_DOMAIN_NOT_VERIFIED")
        return PolicyDecision(
            endpoint_id=context.endpoint_id,
            mode=mode.value,
            status=STATUS_ALLOWED if not reasons else STATUS_BLOCKED,
            allowed=not reasons,
            formal_report_allowed=False,
            pit_verified=not reasons,
            reasons=tuple(reasons),
        )

    if mode is QueryMode.EXPLORATORY_HISTORICAL:
        return PolicyDecision(
            endpoint_id=context.endpoint_id,
            mode=mode.value,
            status=STATUS_ALLOWED,
            allowed=True,
            formal_report_allowed=False,
            pit_verified=False,
            diagnostics=("EXPLORATORY_ONLY",),
            reasons=tuple(reasons),
        )

    if mode is QueryMode.FORMAL_RESEARCH:
        eligibility = context.eligibility or {}
        if not eligibility.get("formal_report_allowed"):
            reasons.append("FORMAL_RESEARCH_WITHOUT_ELIGIBILITY")
        return PolicyDecision(
            endpoint_id=context.endpoint_id,
            mode=mode.value,
            status=STATUS_ALLOWED if not reasons else STATUS_BLOCKED,
            allowed=not reasons,
            formal_report_allowed=not reasons,
            pit_verified=bool(eligibility.get("eligible")),
            reasons=tuple(reasons),
        )

    return PolicyDecision(
        endpoint_id=context.endpoint_id,
        mode=mode.value,
        status=STATUS_UNKNOWN,
        allowed=False,
        formal_report_allowed=False,
        pit_verified=False,
        reasons=("UNKNOWN_UNVERIFIED",),
    )


def require_read_allowed(context: HistoricalReadContext) -> PolicyDecision:
    decision = evaluate_policy(context)
    if not decision.allowed:
        raise ReadNotAllowed("；".join(decision.reasons) or decision.status)
    return decision


def shadow_evaluate(endpoint_id: str, **kwargs) -> dict:
    """Shadow validation：只返回策略判断，不改变 API 响应。"""
    mode = policy_for(endpoint_id)
    context = HistoricalReadContext(endpoint_id=endpoint_id, query_mode=mode, **kwargs)
    decision = evaluate_policy(context)
    payload = decision.as_dict()
    payload["shadow"] = True
    payload["response_changed"] = False
    return payload
