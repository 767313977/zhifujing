"""M6.7.4 B9：PIT / Universe 未来数据源适配层协议（不实现真实网络客户端）。

本模块只定义供应商无关的内部契约，供未来接入历史 ST/退市/停牌与历史成分数据：

- `ProviderAdapter`：能力、覆盖期、拉取、payload 校验；
- 授权：purpose / dataset / storage 必须显式允许，预算必须 > 0；
- 事件时间：`effective_from`（生效）与 `known_at`（可知）分离，公告不得回填历史；
- 幂等：同一 source_record_id + revision 重复拉取返回同一结果；
- 更正：`supersedes` 链，禁止环；
- fixture 永远只能得到 `FIXTURE` 质量，不能产生正式 PASS。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol, runtime_checkable

QUALITY_PASS = "PASS"
QUALITY_FIXTURE = "FIXTURE"
QUALITY_PARTIAL = "PARTIAL"

STATUS_TYPES = {"ST", "DELISTED", "DELISTING_ARRANGEMENT", "SUSPENDED", "NORMAL"}
UNIVERSE_TYPES = {"INDEX", "SECTOR", "CUSTOM"}
UNIVERSE_STATES = {"INCLUDED", "EXCLUDED", "UNKNOWN"}


class ProviderError(RuntimeError):
    """供应商契约错误基类。"""


class AuthorizationError(ProviderError):
    """purpose / dataset / storage 未授权。"""


class BudgetExceeded(ProviderError):
    """请求预算耗尽；不得继续调用真实供应商。"""


class CoverageError(ProviderError):
    """请求日期在覆盖期外。"""


class PayloadInvalid(ProviderError):
    """payload 字段缺失/自相矛盾。"""


@dataclass(frozen=True)
class ProviderRequest:
    purpose: str
    dataset: str
    storage: str
    security_id: str | None = None
    as_of_date: date | None = None
    known_at: str | None = None


@dataclass
class ProviderAuthorization:
    allowed_purposes: frozenset[str]
    allowed_datasets: frozenset[str]
    allowed_storage: frozenset[str]
    request_budget: int

    def check(self, request: ProviderRequest) -> None:
        if request.purpose not in self.allowed_purposes:
            raise AuthorizationError(f"purpose 未授权：{request.purpose}")
        if request.dataset not in self.allowed_datasets:
            raise AuthorizationError(f"dataset 未授权：{request.dataset}")
        if request.storage not in self.allowed_storage:
            raise AuthorizationError(f"storage 未授权：{request.storage}")
        if self.request_budget <= 0:
            raise BudgetExceeded("请求预算为 0，禁止调用供应商")


@dataclass(frozen=True)
class Coverage:
    dataset: str
    earliest: date
    latest: date


@dataclass
class SecurityStatusRecord:
    security_id: str
    status_type: str
    effective_from: date
    effective_to: date | None
    announced_at: str | None
    known_at: str
    ingested_at: str | None = None
    source_id: str | None = None
    source_record_id: str | None = None
    revision: int = 1
    supersedes: str | None = None
    quality_status: str = QUALITY_PARTIAL


@dataclass
class UniverseRecord:
    security_id: str
    universe_type: str
    state: str
    effective_from: date
    effective_to: date | None
    known_at: str
    source_id: str | None
    evidence_id: str | None
    revision: int = 1
    coverage_status: str = "IN_COVERAGE"


def validate_security_status(record: SecurityStatusRecord) -> dict:
    flags: list[str] = []
    if not record.security_id:
        flags.append("SECURITY_ID_MISSING")
    if record.status_type not in STATUS_TYPES:
        flags.append("STATUS_TYPE_UNKNOWN")
    if record.effective_to is not None and record.effective_to < record.effective_from:
        flags.append("EFFECTIVE_RANGE_INVALID")
    if not record.known_at:
        flags.append("KNOWN_AT_MISSING")
    if record.announced_at and record.known_at and record.known_at < record.announced_at:
        flags.append("KNOWN_BEFORE_ANNOUNCED")
    if not record.source_id or not record.source_record_id:
        flags.append("SOURCE_IDENTITY_MISSING")
    if record.revision < 1:
        flags.append("REVISION_INVALID")
    return {"valid": not flags, "flags": flags}


def validate_universe(record: UniverseRecord) -> dict:
    flags: list[str] = []
    if not record.security_id:
        flags.append("SECURITY_ID_MISSING")
    if record.universe_type not in UNIVERSE_TYPES:
        flags.append("UNIVERSE_TYPE_UNKNOWN")
    if record.state not in UNIVERSE_STATES:
        flags.append("UNIVERSE_STATE_UNKNOWN")
    if record.effective_to is not None and record.effective_to < record.effective_from:
        flags.append("EFFECTIVE_RANGE_INVALID")
    if not record.known_at:
        flags.append("KNOWN_AT_MISSING")
    if not record.source_id or not record.evidence_id:
        flags.append("SOURCE_IDENTITY_MISSING")
    if record.revision < 1:
        flags.append("REVISION_INVALID")
    return {"valid": not flags, "flags": flags}


def resolve_supersedes(records: list[SecurityStatusRecord]) -> dict[str, SecurityStatusRecord]:
    """把 supersedes 链解析成每个原始记录的最终版本；检测环与悬空引用。"""
    by_id = {record.source_record_id: record for record in records if record.source_record_id}
    for record in records:
        if record.supersedes and record.supersedes not in by_id:
            raise PayloadInvalid(f"supersedes 指向不存在的记录：{record.supersedes}")
    heads: dict[str, SecurityStatusRecord] = {}
    for key, record in by_id.items():
        cursor = record
        seen = {key}
        while True:
            child = next(
                (item for item in records if item.supersedes == cursor.source_record_id),
                None,
            )
            if child is None:
                break
            if child.source_record_id in seen:
                raise PayloadInvalid(f"supersedes 链存在环：{key}")
            seen.add(child.source_record_id or "")
            cursor = child
        heads[key] = cursor
    return heads


def pick_current(records: list[SecurityStatusRecord]) -> dict[str, SecurityStatusRecord]:
    """按 (source_record_id) 取 revision 最高、未被更新的记录。"""
    latest: dict[str, SecurityStatusRecord] = {}
    superseded = {record.supersedes for record in records if record.supersedes}
    for record in records:
        if record.source_record_id in superseded:
            continue
        key = record.source_record_id or record.security_id
        current = latest.get(key)
        if current is None or record.revision > current.revision:
            latest[key] = record
    return latest


def check_coverage(day: date, coverage: Coverage) -> dict:
    if day < coverage.earliest or day > coverage.latest:
        return {
            "status": "OUTSIDE_COVERAGE",
            "covered": False,
            "coverage": {"dataset": coverage.dataset, "earliest": str(coverage.earliest), "latest": str(coverage.latest)},
        }
    return {"status": "IN_COVERAGE", "covered": True}


@runtime_checkable
class ProviderAdapter(Protocol):
    def capabilities(self) -> dict: ...
    def get_coverage(self, dataset: str) -> Coverage: ...
    def fetch_security_status(self, request: ProviderRequest) -> list[SecurityStatusRecord]: ...
    def fetch_historical_universe(self, request: ProviderRequest) -> list[UniverseRecord]: ...
    def validate_payload(self, payload: object) -> dict: ...


@dataclass
class PayloadLog:
    """已取 payload 的审计记录（默认不持久化原始 payload）。"""

    request_key: str
    digest: str
    count: int
    fixture: bool


@dataclass
class FakeProvider:
    """测试用供应商：**不发网络**、受预算与授权约束、结果可重复。"""

    authorization: ProviderAuthorization
    coverage: Coverage
    status_records: list[SecurityStatusRecord] = field(default_factory=list)
    universe_records: list[UniverseRecord] = field(default_factory=list)
    calls: int = 0
    log: list[PayloadLog] = field(default_factory=list)
    _cache: dict[str, object] = field(default_factory=dict, repr=False)

    def capabilities(self) -> dict:
        return {
            "provider": "FakeProvider",
            "network": False,
            "fixture": True,
            "datasets": sorted(self.authorization.allowed_datasets),
        }

    def get_coverage(self, dataset: str) -> Coverage:
        if dataset != self.coverage.dataset:
            raise CoverageError(f"未登记覆盖期：{dataset}")
        return self.coverage

    def _consume(self, request: ProviderRequest) -> str:
        self.authorization.check(request)
        self.calls += 1
        if self.calls > self.authorization.request_budget:
            raise BudgetExceeded("累计请求超过授权预算")
        key = "|".join(
            (
                request.dataset,
                request.security_id or "",
                str(request.as_of_date or ""),
                request.known_at or "",
                request.storage,
            )
        )
        return key

    def fetch_security_status(self, request: ProviderRequest) -> list[SecurityStatusRecord]:
        key = self._consume(request)
        if key in self._cache:
            return list(self._cache[key])  # type: ignore[arg-type]
        if request.as_of_date is not None:
            verdict = check_coverage(request.as_of_date, self.coverage)
            if not verdict["covered"]:
                raise CoverageError(f"{verdict['status']}：{request.as_of_date}")
        records = [item for item in self.status_records if not request.security_id or item.security_id == request.security_id]
        for record in records:
            verdict = validate_security_status(record)
            if not verdict["valid"]:
                raise PayloadInvalid(f"status payload 非法：{verdict['flags']}")
            if record.known_at > (request.known_at or record.known_at):
                raise PayloadInvalid(f"记录 {record.source_record_id} 的 known_at 晚于请求")
            if request.as_of_date is not None and record.effective_from > request.as_of_date:
                raise PayloadInvalid("不得返回未来生效的记录")
        self._cache[key] = list(records)
        self.log.append(PayloadLog(key, _digest(records), len(records), True))
        return list(records)

    def fetch_historical_universe(self, request: ProviderRequest) -> list[UniverseRecord]:
        key = self._consume(request)
        if key in self._cache:
            return list(self._cache[key])  # type: ignore[arg-type]
        if request.as_of_date is not None:
            verdict = check_coverage(request.as_of_date, self.coverage)
            if not verdict["covered"]:
                raise CoverageError(f"{verdict['status']}：{request.as_of_date}")
        records = [item for item in self.universe_records if not request.security_id or item.security_id == request.security_id]
        for record in records:
            verdict = validate_universe(record)
            if not verdict["valid"]:
                raise PayloadInvalid(f"universe payload 非法：{verdict['flags']}")
        self._cache[key] = list(records)
        self.log.append(PayloadLog(key, _digest(records), len(records), True))
        return list(records)

    def validate_payload(self, payload: object) -> dict:
        records = payload if isinstance(payload, list) else [payload]
        results = []
        for record in records:
            if isinstance(record, SecurityStatusRecord):
                results.append(validate_security_status(record))
            elif isinstance(record, UniverseRecord):
                results.append(validate_universe(record))
            else:
                results.append({"valid": False, "flags": ["UNKNOWN_RECORD_TYPE"]})
        return {
            "valid": all(item["valid"] for item in results),
            "results": results,
            "quality_status": QUALITY_FIXTURE,
            "formal_report_allowed": False,
        }


def _digest(records) -> str:
    payload = json.dumps([record.__dict__ for record in records], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
