"""M6.7.1 B6：历史证券池（universe）构建契约。

原则：

- 有证据的纳入/剔除进 `included` / `excluded`；
- 没有历史证据的证券进 `unknown`，**不得**静默丢弃，也不默认纳入；
- 输出必须带 `as_of_date`、`known_at`、`universe_revision` 与质量状态；
- 退市证券不会因为「当前列表里没有」而消失：只要状态证据存在就进 `excluded` 并注明原因。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.services.trend_engine.security_status import (
    SecurityStatus,
    SecurityStatusRepository,
    get_security_status,
)

EXCLUDED_STATUSES = {
    SecurityStatus.DELISTED.value: "DELISTED",
    SecurityStatus.DELISTING_ARRANGEMENT.value: "DELISTING_ARRANGEMENT",
    SecurityStatus.SUSPENDED.value: "SUSPENDED",
}


@dataclass(frozen=True)
class SecurityRef:
    security_id: str
    name: str = ""


@dataclass
class UniverseDecision:
    as_of_date: str
    known_at: str | None
    universe_revision: str
    included: list[str] = field(default_factory=list)
    excluded: list[dict] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    quality_status: str = "UNKNOWN"
    coverage: dict = field(default_factory=dict)


def build_historical_universe(
    *,
    securities: list[SecurityRef],
    as_of_date: str,
    known_at: str | None,
    repository: SecurityStatusRepository | None,
    universe_revision: str,
    strict_pit: bool = True,
) -> UniverseDecision:
    decision = UniverseDecision(as_of_date=as_of_date, known_at=known_at, universe_revision=universe_revision)
    if not universe_revision:
        decision.quality_status = "PARTIAL"
        decision.excluded.append({"security_id": "*", "reason": "UNIVERSE_REVISION_MISSING"})
        return decision

    for item in securities:
        snapshot = get_security_status(
            repository=repository,
            security_id=item.security_id,
            as_of_date=as_of_date,
            known_at=known_at,
            strict_pit=strict_pit,
        )
        decision.evidence_ids.extend([evidence for evidence in snapshot.evidence_ids if evidence])
        if snapshot.status in EXCLUDED_STATUSES:
            decision.excluded.append(
                {
                    "security_id": item.security_id,
                    "reason": EXCLUDED_STATUSES[snapshot.status],
                    "quality_status": snapshot.quality_status,
                }
            )
        elif snapshot.status == SecurityStatus.UNKNOWN.value:
            decision.unknown.append(item.security_id)
        else:
            decision.included.append(item.security_id)

    total = len(securities) or 1
    decision.coverage = {
        "total": len(securities),
        "included": len(decision.included),
        "excluded": len(decision.excluded),
        "unknown": len(decision.unknown),
        "included_ratio": round(len(decision.included) / total, 4),
        "unknown_ratio": round(len(decision.unknown) / total, 4),
    }
    if decision.unknown and decision.excluded:
        decision.quality_status = "PARTIAL"
    elif decision.unknown:
        decision.quality_status = "UNKNOWN"
    elif decision.excluded:
        decision.quality_status = "VERIFIED"
    else:
        decision.quality_status = "VERIFIED"
    return decision


def is_backtest_eligible(decision: UniverseDecision) -> dict:
    """只有 unknown 为空时才允许宣称「历史证券池完整」。"""
    return {
        "eligible": not decision.unknown,
        "unknown_count": len(decision.unknown),
        "reason": "UNKNOWN_MEMBERS_PRESENT" if decision.unknown else "OK",
        "quality_status": decision.quality_status,
    }
