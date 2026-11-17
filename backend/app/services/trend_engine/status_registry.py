"""M6.7.6 B10：状态注册表分层（quality / decision / failure / eligibility）。

背景：M6.7.5 报告里“15 个登记状态”与“17 个分类字符串”是两个层级，不应强行合并。
本模块给出**每层唯一权威 registry**：

- quality：`status_codes.STATUS_REGISTRY`（15 个）；
- decision：`status_codes.STATUS_CATEGORIES` 的 17 个键 → 7 个分类；
- failure：`status_codes.CATEGORY_*`（6 类故障 + OK/NOT_ELIGIBLE）；
- eligibility：`ELIGIBLE / NOT_ELIGIBLE / UNKNOWN`；
- job：`scheduler_temporal.JOB_STATUS_*`。

规则：

- 每个可输出状态必须有 owner 与分类；
- `UNKNOWN / PARTIAL / PIT_UNVERIFIED` 永远不能映射为 PASS；
- 授权拒绝（AUTHORIZATION_REQUIRED）不得降级成数据缺口；
- 内部错误不得返回成功空数组（分类 INTEGRITY，退出码 6）；
- 未登记值 fail closed（`UnknownStatus`）。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from app.services.trend_engine import status_codes as sc

TAXONOMY_VERSION = "m676-status-1"

QUALITY_STATUSES: frozenset[str] = frozenset(sc.STATUS_REGISTRY)
DECISION_CATEGORIES: frozenset[str] = frozenset(sc.STATUS_CATEGORIES.values())
CLASSIFICATION_ONLY: frozenset[str] = frozenset(
    {sc.CATEGORY_AUTHORIZATION, sc.CATEGORY_PARAMETER}
)
FAILURE_CLASSES: frozenset[str] = frozenset(
    {
        sc.CATEGORY_OK,
        sc.CATEGORY_RETRYABLE_TRANSIENT,
        sc.CATEGORY_DATA_GAP,
        sc.CATEGORY_AUTHORIZATION,
        sc.CATEGORY_PARAMETER,
        sc.CATEGORY_INTEGRITY,
        sc.CATEGORY_NOT_ELIGIBLE,
    }
)
ELIGIBILITY_RESULTS: frozenset[str] = frozenset({"ELIGIBLE", "NOT_ELIGIBLE", "UNKNOWN"})
JOB_STATUSES: frozenset[str] = frozenset({"SUCCESS", "PARTIAL", "FAILED"})

#: 每个状态必须有唯一 owner（模块），便于追溯。
OWNERS: dict[str, str] = {
    **{status: "app.services.trend_engine.status_codes" for status in QUALITY_STATUSES},
    sc.CATEGORY_AUTHORIZATION: "app.services.trend_engine.status_codes",
    sc.CATEGORY_PARAMETER: "app.services.trend_engine.status_codes",
}

#: 只能作为分类、没有 quality 语义的字符串（不得拿去当 quality_status）。
CLASSIFICATION_ALIASES: dict[str, str] = {
    sc.CATEGORY_AUTHORIZATION: "授权不足，不能当成普通数据缺口",
    sc.CATEGORY_PARAMETER: "调用参数错误，不属于数据质量",
}

#: 绝不允许进入正式报告的状态。
FORMAL_FORBIDDEN: frozenset[str] = frozenset(
    {
        "PARTIAL",
        "NON_PIT_EXPLORATORY",
        sc.PIT_UNVERIFIED,
        sc.PRICE_DOMAIN_UNKNOWN,
        sc.PRICE_DOMAIN_UNAVAILABLE,
        sc.NOT_BACKTEST_ELIGIBLE,
        sc.OUTSIDE_COVERAGE,
        sc.NO_COVERAGE_DATA,
        sc.CACHE_IDENTITY_INCOMPLETE,
        sc.DATA_REVISION_UNKNOWN,
        sc.VOLUME_MISSING,
        sc.AMOUNT_MISSING,
        sc.DATA_QUALITY_INVALID,
    }
)

#: 严重度（越大越差）；用于 status 合并，不用于把差状态“提升”为 PASS。
SEVERITY: dict[str, int] = {
    "PASS": 0,
    "IN_COVERAGE": 0,
    "PARTIAL": 2,
    "NON_PIT_EXPLORATORY": 3,
    sc.PRICE_DOMAIN_UNKNOWN: 4,
    sc.PRICE_DOMAIN_UNAVAILABLE: 4,
    sc.PIT_UNVERIFIED: 5,
    sc.NOT_BACKTEST_ELIGIBLE: 5,
    sc.OUTSIDE_COVERAGE: 3,
    sc.NO_COVERAGE_DATA: 3,
    sc.CACHE_IDENTITY_INCOMPLETE: 2,
    sc.DATA_REVISION_UNKNOWN: 2,
    sc.VOLUME_MISSING: 2,
    sc.AMOUNT_MISSING: 2,
    sc.DATA_QUALITY_INVALID: 6,
    sc.CATEGORY_AUTHORIZATION: 7,
    sc.CATEGORY_PARAMETER: 6,
    "UNKNOWN": 8,
}


class UnknownStatus(ValueError):
    """未登记状态：必须拒绝，不得猜测或降级。"""


class Layer(str, Enum):
    QUALITY = "QUALITY"
    DECISION = "DECISION"
    FAILURE = "FAILURE"
    ELIGIBILITY = "ELIGIBILITY"
    JOB = "JOB"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class StatusDescriptor:
    value: str
    layer: Layer
    owner: str
    category: str | None
    exit_code: int
    formal_report_allowed: bool
    retryable: bool

    def as_dict(self) -> dict:
        return {
            "value": self.value,
            "layer": self.layer.value,
            "owner": self.owner,
            "category": self.category,
            "exit_code": self.exit_code,
            "formal_report_allowed": self.formal_report_allowed,
            "retryable": self.retryable,
        }


def layer_of(value: str) -> Layer:
    if value in QUALITY_STATUSES:
        return Layer.QUALITY
    if value in CLASSIFICATION_ONLY:
        return Layer.DECISION
    if value in ELIGIBILITY_RESULTS:
        return Layer.ELIGIBILITY
    if value in JOB_STATUSES:
        return Layer.JOB
    if value in FAILURE_CLASSES:
        return Layer.FAILURE
    return Layer.UNKNOWN


def require_known(value: str) -> Layer:
    layer = layer_of(value)
    if layer is Layer.UNKNOWN:
        raise UnknownStatus(f"未登记状态：{value}")
    return layer


def describe(value: str) -> StatusDescriptor:
    layer = require_known(value)
    if layer is Layer.QUALITY:
        info = sc.describe_status(value)
        return StatusDescriptor(
            value=value,
            layer=layer,
            owner=OWNERS[value],
            category=sc.category_for(value),
            exit_code=sc.exit_code_for(value),
            formal_report_allowed=bool(info["formal_report_allowed"]),
            retryable=bool(info["retryable"]),
        )
    if layer is Layer.DECISION:
        return StatusDescriptor(
            value=value,
            layer=layer,
            owner=OWNERS[value],
            category=value,
            exit_code=int(sc.EXIT_CODES[value]),
            formal_report_allowed=False,
            retryable=False,
        )
    if layer is Layer.ELIGIBILITY:
        return StatusDescriptor(
            value=value,
            layer=layer,
            owner="app.services.trend_engine.pit_guard",
            category=sc.CATEGORY_NOT_ELIGIBLE if value != "ELIGIBLE" else sc.CATEGORY_OK,
            exit_code=int(sc.EXIT_CODES[sc.CATEGORY_NOT_ELIGIBLE]) if value != "ELIGIBLE" else 0,
            formal_report_allowed=value == "ELIGIBLE",
            retryable=False,
        )
    if layer is Layer.JOB:
        return StatusDescriptor(
            value=value,
            layer=layer,
            owner="app.services.trend_engine.scheduler_temporal",
            category=(
                sc.CATEGORY_OK
                if value == "SUCCESS"
                else (sc.CATEGORY_DATA_GAP if value == "PARTIAL" else sc.CATEGORY_INTEGRITY)
            ),
            exit_code=int(sc.exit_code_for("PASS")) if value == "SUCCESS" else int(
                sc.EXIT_CODES[
                    sc.CATEGORY_DATA_GAP if value == "PARTIAL" else sc.CATEGORY_INTEGRITY
                ]
            ),
            formal_report_allowed=value == "SUCCESS",
            retryable=value != "SUCCESS",
        )
    return StatusDescriptor(
        value=value,
        layer=layer,
        owner="app.services.trend_engine.status_codes",
        category=value,
        exit_code=int(sc.EXIT_CODES.get(value, sc.EXIT_CODES[sc.CATEGORY_INTEGRITY])),
        formal_report_allowed=False,
        retryable=value == sc.CATEGORY_RETRYABLE_TRANSIENT,
    )


def severity(value: str) -> int:
    require_known(value)
    return SEVERITY.get(value, SEVERITY["UNKNOWN"])


def merge_statuses(statuses: list[str]) -> str:
    """取最差状态；空列表 → `UNKNOWN`（不得当成 PASS）。"""
    if not statuses:
        return "UNKNOWN"
    worst = statuses[0]
    for status in statuses:
        if severity(status) > severity(worst):
            worst = status
    return worst


def is_pass(value: str) -> bool:
    """只有 PASS / IN_COVERAGE 算 PASS；PARTIAL / UNKNOWN 永不算。"""
    require_known(value)
    return value in {"PASS", "IN_COVERAGE"}


def can_transition(from_value: str, to_value: str) -> bool:
    """状态传播只允许“同 severity 或更差”；不允许把差状态提升为 PASS。"""
    return severity(to_value) >= severity(from_value)


def validate_registry() -> dict:
    """结构自检：每个 quality 状态有 owner / 分类 / 退出码；分类全部可映射。"""
    problems: list[str] = []
    for status in QUALITY_STATUSES:
        if status not in OWNERS:
            problems.append(f"NO_OWNER:{status}")
        if status not in sc.STATUS_CATEGORIES:
            problems.append(f"NO_CATEGORY:{status}")
        category = sc.category_for(status)
        if category not in FAILURE_CLASSES:
            problems.append(f"UNKNOWN_CATEGORY:{status}->{category}")
    for value in CLASSIFICATION_ONLY:
        if value not in sc.EXIT_CODES:
            problems.append(f"NO_EXIT_CODE:{value}")
    for category, code in sc.EXIT_CODES.items():
        if code not in {0, 2, 3, 4, 5, 6}:
            problems.append(f"BAD_EXIT_CODE:{category}={code}")
    for status in FORMAL_FORBIDDEN:
        if status in QUALITY_STATUSES and sc.formal_report_allowed(status):
            problems.append(f"FORMAL_ALLOWED_FOR_FORBIDDEN:{status}")
    if len(QUALITY_STATUSES) != 15:
        problems.append(f"QUALITY_COUNT_CHANGED:{len(QUALITY_STATUSES)}")
    if len(sc.STATUS_CATEGORIES) != 17:
        problems.append(f"CATEGORY_COUNT_CHANGED:{len(sc.STATUS_CATEGORIES)}")
    return {
        "taxonomy_version": TAXONOMY_VERSION,
        "quality_count": len(QUALITY_STATUSES),
        "category_key_count": len(sc.STATUS_CATEGORIES),
        "category_count": len(DECISION_CATEGORIES),
        "failure_count": len(FAILURE_CLASSES),
        "valid": not problems,
        "problems": problems,
    }
