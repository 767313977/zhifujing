"""M6.7.6 B7：统一缓存策略（request memo vs shared cache）。

规则集中在一处，供 API 展示缓存与体检缓存共用：

- `REQUEST_MEMO`：请求内复用，永远允许（不跨请求、不跨线程共享）；
- `SHARED_PROCESS`：进程内跨请求共享，必须能证明身份：
  - PIT：可信 `data_revision` + `known_at` + 可信价格域 + PIT 策略版本；
  - RAW / CURRENT：可信 revision **或** 数据集 fingerprint（如最新数据日）；
  - 两者都没有 → 拒绝（调用方必须退回 request memo / no-cache）；
- `SHARED_CROSS_PROCESS`：当前仓库没有 Redis 等共享后端 → 一律拒绝；
- 未登记 `query_mode` → 只允许 request memo（fail closed）。
"""

from __future__ import annotations

from dataclasses import dataclass

REQUEST_MEMO = "REQUEST_MEMO"
SHARED_PROCESS = "SHARED_PROCESS"
SHARED_CROSS_PROCESS = "SHARED_CROSS_PROCESS"

SCOPE_VALUES = frozenset({REQUEST_MEMO, SHARED_PROCESS, SHARED_CROSS_PROCESS})
KNOWN_MODES = frozenset(
    {
        "CURRENT_SNAPSHOT_ONLY",
        "HISTORICAL_RAW_DISPLAY",
        "HISTORICAL_PIT_DISPLAY",
        "EXPLORATORY_HISTORICAL",
        "FORMAL_RESEARCH",
    }
)
_UNTRUSTED_REVISIONS = frozenset({"", "UNKNOWN", "NO_REVISION", "DATA_REVISION_UNKNOWN"})
_UNTRUSTED_PRICE_DOMAINS = frozenset({"", "UNKNOWN", "SYNTHETIC_RETURN_CHAIN"})


@dataclass(frozen=True)
class CachePolicyDecision:
    allowed: bool
    scope: str
    reason: str
    requires_revision: bool

    def as_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "scope": self.scope,
            "reason": self.reason,
            "requires_revision": self.requires_revision,
        }


def trusted_revision(data_revision: str | None) -> bool:
    return bool(data_revision) and str(data_revision) not in _UNTRUSTED_REVISIONS


def evaluate_cache_policy(
    *,
    query_mode: str,
    requested_scope: str = SHARED_PROCESS,
    data_revision: str | None = None,
    known_at: str | None = None,
    dataset_fingerprint: str | None = None,
    price_domain: str | None = None,
    pit_policy_version: str | None = None,
) -> CachePolicyDecision:
    if requested_scope not in SCOPE_VALUES:
        return CachePolicyDecision(False, str(requested_scope), "UNKNOWN_SCOPE", False)
    if requested_scope == REQUEST_MEMO:
        return CachePolicyDecision(True, REQUEST_MEMO, "REQUEST_SCOPED", False)
    if requested_scope == SHARED_CROSS_PROCESS:
        return CachePolicyDecision(
            False, SHARED_CROSS_PROCESS, "NO_CROSS_PROCESS_BACKEND", False
        )
    if query_mode not in KNOWN_MODES:
        return CachePolicyDecision(False, SHARED_PROCESS, "UNKNOWN_QUERY_MODE", False)

    if query_mode == "HISTORICAL_PIT_DISPLAY":
        if not trusted_revision(data_revision):
            return CachePolicyDecision(False, SHARED_PROCESS, "PIT_REVISION_UNTRUSTED", True)
        if not known_at:
            return CachePolicyDecision(False, SHARED_PROCESS, "PIT_KNOWN_AT_MISSING", True)
        if (price_domain or "") in _UNTRUSTED_PRICE_DOMAINS:
            return CachePolicyDecision(False, SHARED_PROCESS, "PIT_PRICE_DOMAIN_UNTRUSTED", True)
        if not pit_policy_version:
            return CachePolicyDecision(False, SHARED_PROCESS, "PIT_POLICY_MISSING", True)
        return CachePolicyDecision(True, SHARED_PROCESS, "PIT_IDENTITY_COMPLETE", True)

    if trusted_revision(data_revision):
        return CachePolicyDecision(True, SHARED_PROCESS, "REVISION_TRUSTED", False)
    if dataset_fingerprint:
        return CachePolicyDecision(True, SHARED_PROCESS, "DATASET_FINGERPRINT_PRESENT", False)
    return CachePolicyDecision(False, SHARED_PROCESS, "REVISION_UNKNOWN_NO_FINGERPRINT", False)
