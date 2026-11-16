"""M6.7.3 B8：质量/错误状态字典与传播规则。

所有模块返回的状态必须能在这里找到定义：来源、含义、是否可重试、能否进入正式报告、
能否缓存、调用方下一步。禁止把状态压成空数组或普通成功。
"""

from __future__ import annotations

import hashlib
import json

PRICE_DOMAIN_UNKNOWN = "PRICE_DOMAIN_UNKNOWN"
PRICE_DOMAIN_UNAVAILABLE = "PRICE_DOMAIN_UNAVAILABLE"
PIT_UNVERIFIED = "PIT_UNVERIFIED"
NOT_BACKTEST_ELIGIBLE = "NOT_BACKTEST_ELIGIBLE"
OUTSIDE_COVERAGE = "OUTSIDE_COVERAGE"
NO_COVERAGE_DATA = "NO_COVERAGE_DATA"
CACHE_IDENTITY_INCOMPLETE = "CACHE_IDENTITY_INCOMPLETE"
DATA_REVISION_UNKNOWN = "DATA_REVISION_UNKNOWN"
VOLUME_MISSING = "VOLUME_MISSING"
AMOUNT_MISSING = "AMOUNT_MISSING"
DATA_QUALITY_INVALID = "DATA_QUALITY_INVALID"

STATUS_REGISTRY: dict[str, dict] = {
    "PASS": {
        "meaning": "证据齐全，可用于正式报告",
        "retryable": False,
        "formal_report_allowed": True,
        "cacheable": True,
        "next_action": "正常使用",
    },
    "PARTIAL": {
        "meaning": "部分证据可用，需标注限制",
        "retryable": True,
        "formal_report_allowed": False,
        "cacheable": True,
        "next_action": "补齐证据后再进入正式统计",
    },
    "NON_PIT_EXPLORATORY": {
        "meaning": "探索性研究，非 PIT",
        "retryable": False,
        "formal_report_allowed": False,
        "cacheable": True,
        "next_action": "只作为探索结论，不得混入正式准入",
    },
    "IN_COVERAGE": {
        "meaning": "查询日期在数据集覆盖区间内",
        "retryable": False,
        "formal_report_allowed": True,
        "cacheable": True,
        "next_action": "正常使用",
    },
    PRICE_DOMAIN_UNKNOWN: {
        "meaning": "价格口径未知，不能当 RAW 或复权价使用",
        "retryable": False,
        "formal_report_allowed": False,
        "cacheable": False,
        "next_action": "补齐价格域元数据或拒绝该序列",
    },
    PRICE_DOMAIN_UNAVAILABLE: {
        "meaning": "需要正式复权但当前无可用因子",
        "retryable": False,
        "formal_report_allowed": False,
        "cacheable": False,
        "next_action": "接入已核验因子后再运行",
    },
    PIT_UNVERIFIED: {
        "meaning": "缺 known_at 或历史状态来源，PIT 不合格",
        "retryable": False,
        "formal_report_allowed": False,
        "cacheable": False,
        "next_action": "改用探索模式并标注，或补齐历史状态源",
    },
    NOT_BACKTEST_ELIGIBLE: {
        "meaning": "universe/PIT 未通过准入",
        "retryable": False,
        "formal_report_allowed": False,
        "cacheable": False,
        "next_action": "修正 universe 或状态证据后重跑",
    },
    OUTSIDE_COVERAGE: {
        "meaning": "请求日期早于/晚于数据集覆盖区间",
        "retryable": False,
        "formal_report_allowed": False,
        "cacheable": False,
        "next_action": "调整日期或回补数据",
    },
    NO_COVERAGE_DATA: {
        "meaning": "数据集没有任何覆盖记录（不是该日无成分）",
        "retryable": False,
        "formal_report_allowed": False,
        "cacheable": False,
        "next_action": "先采集数据，不得解释为空结果",
    },
    CACHE_IDENTITY_INCOMPLETE: {
        "meaning": "缓存身份字段缺失或非法",
        "retryable": True,
        "formal_report_allowed": False,
        "cacheable": False,
        "next_action": "走 no-cache 路径并修复身份提供者",
    },
    DATA_REVISION_UNKNOWN: {
        "meaning": "data_revision 未安装或不可读",
        "retryable": True,
        "formal_report_allowed": False,
        "cacheable": False,
        "next_action": "no-cache；在隔离库安装 revision 后再启用",
    },
    VOLUME_MISSING: {
        "meaning": "成交量缺失（None/未采集），不是真实 0",
        "retryable": True,
        "formal_report_allowed": False,
        "cacheable": True,
        "next_action": "量能类指标返回不可用；纯价格指标可继续",
    },
    AMOUNT_MISSING: {
        "meaning": "成交额缺失（None/未采集），不是真实 0",
        "retryable": True,
        "formal_report_allowed": False,
        "cacheable": True,
        "next_action": "流动性/资金流指标返回不可用",
    },
    DATA_QUALITY_INVALID: {
        "meaning": "NaN/inf/负值或违反字段契约",
        "retryable": False,
        "formal_report_allowed": False,
        "cacheable": False,
        "next_action": "拒绝该行/序列并回溯数据源",
    },
}


def describe_status(status: str) -> dict:
    entry = STATUS_REGISTRY.get(status)
    if entry is None:
        return {
            "status": status,
            "known": False,
            "meaning": "未登记状态（必须补登记，不得当作成功）",
            "retryable": False,
            "formal_report_allowed": False,
            "cacheable": False,
            "next_action": "停止使用该状态并补文档",
        }
    return {"status": status, "known": True, **entry}


def formal_report_allowed(status: str) -> bool:
    return bool(describe_status(status)["formal_report_allowed"])


def propagate_statuses(statuses: list[str]) -> str:
    """按最差状态传播：未登记/REJECTED 类优先。"""
    if not statuses:
        return "UNKNOWN"
    for status in statuses:
        if not describe_status(status)["formal_report_allowed"]:
            return status
    return statuses[0]


# ---------------------------------------------------------------- M6.7.4 故障分类

CATEGORY_OK = "OK"
CATEGORY_RETRYABLE_TRANSIENT = "RETRYABLE_TRANSIENT"
CATEGORY_DATA_GAP = "NON_RETRYABLE_DATA_GAP"
CATEGORY_AUTHORIZATION = "AUTHORIZATION_REQUIRED"
CATEGORY_PARAMETER = "PARAMETER_ERROR"
CATEGORY_INTEGRITY = "DATA_INTEGRITY_FAILURE"
CATEGORY_NOT_ELIGIBLE = "NOT_ELIGIBLE"

STATUS_CATEGORIES: dict[str, str] = {
    "PASS": CATEGORY_OK,
    "IN_COVERAGE": CATEGORY_OK,
    "PARTIAL": CATEGORY_DATA_GAP,
    "NON_PIT_EXPLORATORY": CATEGORY_DATA_GAP,
    PRICE_DOMAIN_UNKNOWN: CATEGORY_DATA_GAP,
    PRICE_DOMAIN_UNAVAILABLE: CATEGORY_DATA_GAP,
    PIT_UNVERIFIED: CATEGORY_NOT_ELIGIBLE,
    NOT_BACKTEST_ELIGIBLE: CATEGORY_NOT_ELIGIBLE,
    OUTSIDE_COVERAGE: CATEGORY_DATA_GAP,
    NO_COVERAGE_DATA: CATEGORY_DATA_GAP,
    CACHE_IDENTITY_INCOMPLETE: CATEGORY_RETRYABLE_TRANSIENT,
    DATA_REVISION_UNKNOWN: CATEGORY_RETRYABLE_TRANSIENT,
    VOLUME_MISSING: CATEGORY_RETRYABLE_TRANSIENT,
    AMOUNT_MISSING: CATEGORY_RETRYABLE_TRANSIENT,
    DATA_QUALITY_INVALID: CATEGORY_INTEGRITY,
    "AUTHORIZATION_REQUIRED": CATEGORY_AUTHORIZATION,
    "PARAMETER_ERROR": CATEGORY_PARAMETER,
}

#: M6.7.5 §14.2 契约：0 成功 / 2 参数 / 3 数据缺口 / 4 准入拒绝 / 5 授权 / 6 完整性。
#: 可重试暂时故障按「数据缺口」返回 3（调用方可重试）。
EXIT_CODES: dict[str, int] = {
    CATEGORY_OK: 0,
    CATEGORY_PARAMETER: 2,
    CATEGORY_DATA_GAP: 3,
    CATEGORY_RETRYABLE_TRANSIENT: 3,
    CATEGORY_NOT_ELIGIBLE: 4,
    CATEGORY_AUTHORIZATION: 5,
    CATEGORY_INTEGRITY: 6,
}


def category_for(status: str) -> str:
    """未登记状态一律按数据缺口处理（不得当作成功）。"""
    return STATUS_CATEGORIES.get(status, CATEGORY_DATA_GAP)


def exit_code_for(status: str) -> int:
    """CLI / job 的统一退出码：0 只有 PASS/IN_COVERAGE 才能拿到。"""
    return EXIT_CODES[category_for(status)]


def diagnostic_summary(statuses: list[str], *, context: str | None = None) -> dict:
    """可读诊断摘要：只输出状态与分类，不输出 token / 绝对路径 / 供应商原始数据。"""
    entries = []
    worst = "PASS"
    worst_rank = -1
    rank = {
        CATEGORY_OK: 0,
        CATEGORY_RETRYABLE_TRANSIENT: 1,
        CATEGORY_DATA_GAP: 2,
        CATEGORY_PARAMETER: 3,
        CATEGORY_NOT_ELIGIBLE: 4,
        CATEGORY_AUTHORIZATION: 5,
        CATEGORY_INTEGRITY: 6,
    }
    for status in statuses:
        info = describe_status(status)
        category = category_for(status)
        entries.append(
            {
                "status": status,
                "category": category,
                "retryable": info["retryable"],
                "formal_report_allowed": info["formal_report_allowed"],
                "next_action": info["next_action"],
            }
        )
        if rank[category] > worst_rank:
            worst_rank = rank[category]
            worst = status
    return {
        "context": context or "",
        "worst_status": worst,
        "worst_category": category_for(worst),
        "exit_code": exit_code_for(worst),
        "items": entries,
    }


def diagnostic_id(*parts: str, status: str = "") -> str:
    """稳定诊断 ID：用于 request → service → cache → revision → artifact 关联。

    只接受短标识；不输出路径/密钥。
    """
    payload = json.dumps([*parts, status], ensure_ascii=False, separators=(",", ":"))
    return "diag-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
