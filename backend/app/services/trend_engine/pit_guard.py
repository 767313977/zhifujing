"""M6.7.2 B5/B6：回测与研究准入守卫（PIT / universe）。

严格模式在没有授权历史状态源时必须阻断：

- `STRICT_PIT`：要求 `as_of_date`、`known_at`、历史状态证据；
- `CURRENT_SNAPSHOT_ONLY`：只用于当前展示/诊断，不得进入历史回测；
- `NON_PIT_EXPLORATORY`：允许探索性运行，但结果标记为非 PIT，不得进入正式统计。

本模块纯函数，不查库、不写库。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class ResearchMode(str, Enum):
    STRICT_PIT = "STRICT_PIT"
    CURRENT_SNAPSHOT_ONLY = "CURRENT_SNAPSHOT_ONLY"
    NON_PIT_EXPLORATORY = "NON_PIT_EXPLORATORY"


class NotBacktestEligible(RuntimeError):
    """严格模式下样本不满足 PIT / universe 准入。"""


STATUS_PASS = "PASS"
STATUS_PARTIAL = "PARTIAL"
STATUS_PIT_UNVERIFIED = "PIT_UNVERIFIED"
STATUS_NOT_ELIGIBLE = "NOT_BACKTEST_ELIGIBLE"
STATUS_EXPLORATORY = "NON_PIT_EXPLORATORY"


@dataclass
class EligibilityResult:
    mode: str
    status: str
    eligible: bool
    formal_report_allowed: bool
    reasons: list[str] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "mode": self.mode,
            "status": self.status,
            "eligible": self.eligible,
            "formal_report_allowed": self.formal_report_allowed,
            "reasons": list(self.reasons),
            "metrics": dict(self.metrics),
        }


def evaluate_backtest_eligibility(
    *,
    mode: ResearchMode | str,
    as_of_date: str | None = None,
    known_at: str | None = None,
    universe_decision=None,
    status_quality: str | None = None,
    total_samples: int = 0,
) -> EligibilityResult:
    """统一准入判定。

    `universe_decision` 传入 `universe.UniverseDecision`；`status_quality` 传入
    历史状态查询的 `quality_status`（如 `VERIFIED/PARTIAL/PIT_UNVERIFIED`）。
    """
    try:
        parsed = ResearchMode(mode)
    except ValueError:
        return EligibilityResult(
            mode=str(mode),
            status=STATUS_NOT_ELIGIBLE,
            eligible=False,
            formal_report_allowed=False,
            reasons=["UNKNOWN_RESEARCH_MODE"],
        )

    if parsed is ResearchMode.NON_PIT_EXPLORATORY:
        return EligibilityResult(
            mode=parsed.value,
            status=STATUS_EXPLORATORY,
            eligible=True,
            formal_report_allowed=False,
            reasons=["NON_PIT_EXPLORATORY_MODE"],
            metrics={"total_samples": total_samples},
        )

    if parsed is ResearchMode.CURRENT_SNAPSHOT_ONLY:
        return EligibilityResult(
            mode=parsed.value,
            status=STATUS_PIT_UNVERIFIED,
            eligible=False,
            formal_report_allowed=False,
            reasons=["CURRENT_SNAPSHOT_NOT_HISTORICAL"],
            metrics={"total_samples": total_samples},
        )

    reasons: list[str] = []
    if not as_of_date:
        reasons.append("AS_OF_DATE_REQUIRED")
    if not known_at:
        reasons.append("KNOWN_AT_REQUIRED")
    if status_quality is None:
        reasons.append("STATUS_SOURCE_MISSING")
    elif status_quality not in {"VERIFIED", "OK"}:
        reasons.append(f"STATUS_{status_quality}")

    metrics = {"total_samples": total_samples}
    if universe_decision is not None:
        metrics.update(
            {
                "universe_total": len(universe_decision.included)
                + len(universe_decision.excluded)
                + len(universe_decision.unknown),
                "included": len(universe_decision.included),
                "excluded": len(universe_decision.excluded),
                "unknown": len(universe_decision.unknown),
                "universe_revision": universe_decision.universe_revision,
                "universe_quality": universe_decision.quality_status,
            }
        )
        if universe_decision.unknown:
            reasons.append("UNIVERSE_UNKNOWN_MEMBERS")
        if not universe_decision.universe_revision:
            reasons.append("UNIVERSE_REVISION_MISSING")

    if reasons:
        unverified = any(reason in {"KNOWN_AT_REQUIRED", "STATUS_SOURCE_MISSING"} for reason in reasons) or any(
            reason.startswith("STATUS_PIT_") for reason in reasons
        )
        return EligibilityResult(
            mode=parsed.value,
            status=STATUS_PIT_UNVERIFIED if unverified else STATUS_NOT_ELIGIBLE,
            eligible=False,
            formal_report_allowed=False,
            reasons=reasons,
            metrics=metrics,
        )

    return EligibilityResult(
        mode=parsed.value,
        status=STATUS_PASS,
        eligible=True,
        formal_report_allowed=True,
        reasons=[],
        metrics=metrics,
    )


def require_backtest_eligible(result: EligibilityResult) -> None:
    """严格模式入口：不合格直接阻断。"""
    if not result.eligible or not result.formal_report_allowed:
        raise NotBacktestEligible("；".join(result.reasons) or result.status)


def evaluate_universe_coverage(decision) -> dict:
    """幸存者偏差诊断：unknown / excluded / 覆盖率原样返回，不补数。"""
    return {
        "as_of_date": decision.as_of_date,
        "known_at": decision.known_at,
        "universe_revision": decision.universe_revision,
        "included": len(decision.included),
        "excluded": len(decision.excluded),
        "unknown": len(decision.unknown),
        "coverage": dict(decision.coverage),
        "quality_status": decision.quality_status,
        "backtest_eligible": not decision.unknown,
        "exclusion_reasons": sorted({item.get("reason", "") for item in decision.excluded if item.get("reason")}),
    }
