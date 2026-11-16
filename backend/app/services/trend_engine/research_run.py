"""M6.7.4 B10：研究结果可复现性与 replay 校验。

固定输入身份 → 同一 manifest；结果哈希只由「身份 + 产物内容」决定。
缺失字段一律显式 UNKNOWN，不自动补当前值；未固定 seed 的随机实验不得冒充确定性。
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from dataclasses import asdict, dataclass, field

UNKNOWN = "UNKNOWN"

IDENTITY_FIELDS = (
    "code_sha",
    "branch",
    "params_hash",
    "algorithm_version",
    "data_revision",
    "db_fingerprint",
    "price_domain",
    "pit_policy_version",
    "universe_revision",
    "as_of_date",
    "known_at",
    "timezone",
    "calendar_version",
    "random_seed",
)


class DeterminismError(RuntimeError):
    """要求确定性但输入未固定。"""


@dataclass(frozen=True)
class RunIdentity:
    code_sha: str = UNKNOWN
    branch: str = UNKNOWN
    params_hash: str = UNKNOWN
    algorithm_version: str = UNKNOWN
    data_revision: str = UNKNOWN
    db_fingerprint: str = UNKNOWN
    price_domain: str = UNKNOWN
    pit_policy_version: str = UNKNOWN
    universe_revision: str = UNKNOWN
    as_of_date: str | None = None
    known_at: str | None = None
    timezone: str = "Asia/Shanghai"
    calendar_version: str = UNKNOWN
    random_seed: int | None = None
    runtime: dict = field(default_factory=dict)
    unknown_reasons: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def _canonical(payload) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def build_run_manifest(identity: RunIdentity) -> dict:
    """补齐 runtime 信息；缺字段保留 UNKNOWN 并要求原因。"""
    payload = identity.as_dict()
    if not payload["runtime"]:
        payload["runtime"] = {
            "python": platform.python_version(),
            "implementation": sys.implementation.name,
        }
    missing = [
        name
        for name in IDENTITY_FIELDS
        if payload.get(name) in (None, "", UNKNOWN)
        and name not in {"as_of_date", "known_at", "random_seed"}
        and name not in payload["unknown_reasons"]
    ]
    payload["missing_without_reason"] = missing
    payload["manifest_hash"] = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest().upper()
    return payload


def result_hash(result) -> str:
    """产物内容哈希：稳定序列化（排序键），NaN/inf 由 default=str 处理。"""
    if isinstance(result, (bytes, bytearray)):
        body = bytes(result)
    else:
        body = _canonical(result).encode("utf-8")
    return hashlib.sha256(body).hexdigest().upper()


def require_deterministic(identity: RunIdentity, *, stochastic: bool = False) -> None:
    """随机实验必须固定 seed；否则拒绝宣称可复现。"""
    if stochastic and identity.random_seed is None:
        raise DeterminismError("随机实验未固定 random_seed，不得宣称确定性复现")


def compare_runs(previous: dict, current: dict, result_a, result_b) -> dict:
    """给出可解释的差异：哪些身份字段变了、结果哈希是否一致。"""
    changed = sorted(
        name
        for name in IDENTITY_FIELDS + ("runtime",)
        if previous.get(name) != current.get(name)
    )
    hash_a, hash_b = result_hash(result_a), result_hash(result_b)
    return {
        "identical": not changed and hash_a == hash_b,
        "changed_fields": changed,
        "result_hash_a": hash_a,
        "result_hash_b": hash_b,
        "result_hash_equal": hash_a == hash_b,
        "explainable": bool(changed) or hash_a == hash_b,
    }


def validate_legacy_manifest(payload: dict | None) -> dict:
    """旧报告缺 metadata：只能标记，不得伪造补齐。"""
    if not payload:
        return {"known": False, "flags": ["LEGACY_REPORT_WITHOUT_MANIFEST"], "formal_report_allowed": False}
    missing = [name for name in IDENTITY_FIELDS if name not in payload]
    if missing:
        return {
            "known": False,
            "flags": [f"MISSING_{name.upper()}" for name in missing],
            "formal_report_allowed": False,
        }
    return {"known": True, "flags": [], "formal_report_allowed": bool(payload.get("formal_report_allowed"))}
