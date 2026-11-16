"""M6.7.1 B5：证券状态历史化（PIT）契约与查询。

原则：

- 历史状态只能来自带 `available_at` 的事件，不得由当前名称/当前退市名单反推；
- 无来源证据 → `UNKNOWN`，**不得**返回 `NORMAL`；
- 严格 PIT 模式必须提供 `known_at`；
- 同一时点出现多个有效状态 → `CONFLICT`，不擅自选择。

本模块纯内存，不读写数据库。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class SecurityStatus(str, Enum):
    NORMAL = "NORMAL"
    ST = "ST"
    STAR_ST = "STAR_ST"
    DELISTING_RISK = "DELISTING_RISK"
    DELISTING_ARRANGEMENT = "DELISTING_ARRANGEMENT"
    DELISTED = "DELISTED"
    SUSPENDED = "SUSPENDED"
    UNKNOWN = "UNKNOWN"


STATUS_PRIORITY = {
    SecurityStatus.UNKNOWN: 0,
    SecurityStatus.NORMAL: 1,
    SecurityStatus.SUSPENDED: 2,
    SecurityStatus.ST: 3,
    SecurityStatus.STAR_ST: 4,
    SecurityStatus.DELISTING_RISK: 5,
    SecurityStatus.DELISTING_ARRANGEMENT: 6,
    SecurityStatus.DELISTED: 7,
}


@dataclass(frozen=True)
class SecurityStatusEvent:
    security_id: str
    status: str
    effective_from: str
    effective_to: str | None = None
    announced_at: str | None = None
    available_at: str | None = None
    ingested_at: str | None = None
    source: str | None = None
    source_record_id: str | None = None
    revision_id: str | None = None
    is_cancelled: bool = False
    quality_status: str = "UNKNOWN"


@dataclass(frozen=True)
class SecurityStatusSnapshot:
    security_id: str
    as_of_date: str
    known_at: str | None
    status: str
    reason: str
    evidence_ids: tuple[str, ...]
    quality_status: str
    strict_pit: bool


class SecurityStatusRepository(Protocol):
    def events(self, security_id: str) -> list[SecurityStatusEvent]: ...


class InMemoryStatusRepository:
    """离线测试/契约用仓库；不接触真实数据库。"""

    def __init__(self, events: list[SecurityStatusEvent]) -> None:
        self._events = list(events)

    def events(self, security_id: str) -> list[SecurityStatusEvent]:
        return [event for event in self._events if event.security_id == security_id]


def _within(event: SecurityStatusEvent, as_of: str) -> bool:
    if event.effective_from > as_of:
        return False
    if event.effective_to is None:
        return True
    return as_of < event.effective_to


def get_security_status(
    *,
    repository: SecurityStatusRepository | None,
    security_id: str,
    as_of_date: str,
    known_at: str | None = None,
    strict_pit: bool = True,
) -> SecurityStatusSnapshot:
    """查询某证券在 `as_of_date`、按 `known_at` 已知信息下的状态。

    严格 PIT 下 `known_at` 必填；缺失时返回 `UNKNOWN`，不推断。
    """
    if strict_pit and not known_at:
        return SecurityStatusSnapshot(
            security_id=security_id,
            as_of_date=as_of_date,
            known_at=None,
            status=SecurityStatus.UNKNOWN.value,
            reason="KNOWN_AT_REQUIRED",
            evidence_ids=(),
            quality_status="PIT_UNVERIFIED",
            strict_pit=True,
        )
    if repository is None:
        return SecurityStatusSnapshot(
            security_id=security_id,
            as_of_date=as_of_date,
            known_at=known_at,
            status=SecurityStatus.UNKNOWN.value,
            reason="NO_STATUS_SOURCE",
            evidence_ids=(),
            quality_status="PIT_UNVERIFIED",
            strict_pit=strict_pit,
        )

    candidates = []
    for event in repository.events(security_id):
        if event.is_cancelled:
            continue
        if not _within(event, as_of_date):
            continue
        if known_at is not None:
            if not event.available_at:
                continue
            if event.available_at > known_at:
                continue
        candidates.append(event)

    if not candidates:
        return SecurityStatusSnapshot(
            security_id=security_id,
            as_of_date=as_of_date,
            known_at=known_at,
            status=SecurityStatus.UNKNOWN.value,
            reason="NO_MATCHING_EVENT",
            evidence_ids=(),
            quality_status="UNKNOWN",
            strict_pit=strict_pit,
        )

    statuses = {event.status for event in candidates}
    evidence = tuple(event.source_record_id or event.revision_id or "" for event in candidates)
    if len(statuses) > 1:
        return SecurityStatusSnapshot(
            security_id=security_id,
            as_of_date=as_of_date,
            known_at=known_at,
            status=SecurityStatus.UNKNOWN.value,
            reason="CONFLICT",
            evidence_ids=evidence,
            quality_status="CONFLICT",
            strict_pit=strict_pit,
        )

    status = statuses.pop()
    if status not in {item.value for item in SecurityStatus}:
        status = SecurityStatus.UNKNOWN.value
    quality = "VERIFIED" if all(event.available_at for event in candidates) else "PARTIAL"
    return SecurityStatusSnapshot(
        security_id=security_id,
        as_of_date=as_of_date,
        known_at=known_at,
        status=status,
        reason="OK",
        evidence_ids=evidence,
        quality_status=quality,
        strict_pit=strict_pit,
    )


def current_name_heuristic(name: str) -> dict:
    """当前名称启发式：**仅限当前展示/诊断**，不得用于历史回测。

    返回显式标记，避免调用方把它当成 PIT 状态。
    """
    upper = (name or "").upper()
    if "*ST" in upper or "ST*" in upper:
        status = SecurityStatus.STAR_ST.value
    elif "ST" in upper:
        status = SecurityStatus.ST.value
    elif "退" in (name or ""):
        status = SecurityStatus.DELISTED.value
    else:
        status = SecurityStatus.NORMAL.value
    return {
        "status": status,
        "basis": "CURRENT_SNAPSHOT_HEURISTIC",
        "historical_usable": False,
        "note": "基于当前证券简称，不能还原历史 ST/退市状态",
    }


def worse_status(left: str, right: str) -> str:
    """区间合并/多来源时取更严重状态（DELISTED > ... > NORMAL > UNKNOWN）。"""
    try:
        left_enum = SecurityStatus(left)
        right_enum = SecurityStatus(right)
    except ValueError:
        return SecurityStatus.UNKNOWN.value
    return left_enum.value if STATUS_PRIORITY[left_enum] >= STATUS_PRIORITY[right_enum] else right_enum.value
