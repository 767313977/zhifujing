"""M6.7.5 B6：历史 API 缓存身份（内部契约）。

缓存键必须同时区分：端点、查询模式、观察日、known_at、data_revision、
价格域、PIT 策略、universe revision、参数、时区与 schema 版本。

- `CURRENT_SNAPSHOT_ONLY` 与任何历史模式不共享键；
- `HISTORICAL_RAW_DISPLAY` 允许 revision 未知，但显式标记 `NO_REVISION`；
- `HISTORICAL_PIT_DISPLAY` 要求 revision / known_at / 价格域 / PIT 策略齐全；
- 参数顺序不影响键；时区变化必须换键；
- 缓存条目 schema 版本不匹配或键不一致 → fail closed。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date

SCHEMA_VERSION = "m675-api-cache-1"
NO_REVISION = "NO_REVISION"
UNKNOWN = "UNKNOWN"

HISTORICAL_MODES = {
    "HISTORICAL_RAW_DISPLAY",
    "HISTORICAL_PIT_DISPLAY",
    "EXPLORATORY_HISTORICAL",
}


class CacheIdentityError(ValueError):
    """缓存身份不完整或不允许进入该模式。"""


@dataclass(frozen=True)
class HistoricalApiCacheIdentity:
    endpoint_id: str
    query_mode: str
    as_of: date | None = None
    known_at: str | None = None
    data_revision: str | None = None
    price_domain: str = UNKNOWN
    pit_policy_version: str | None = None
    universe_revision: str | None = None
    stock_code: str | None = None
    params: dict = field(default_factory=dict)
    timezone_name: str = "Asia/Shanghai"
    schema_version: str = SCHEMA_VERSION


def _canonical(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def build_historical_api_cache_key(identity: HistoricalApiCacheIdentity) -> str:
    if not identity.endpoint_id:
        raise CacheIdentityError("endpoint_id 不能为空")
    if not identity.query_mode:
        raise CacheIdentityError("query_mode 不能为空")
    if not identity.timezone_name:
        raise CacheIdentityError("timezone 不能为空")
    if identity.schema_version != SCHEMA_VERSION:
        raise CacheIdentityError(f"schema_version 不匹配：{identity.schema_version}")

    mode = identity.query_mode
    if mode in HISTORICAL_MODES and identity.as_of is None:
        raise CacheIdentityError("历史模式必须提供 as_of")

    revision = identity.data_revision
    if mode == "HISTORICAL_PIT_DISPLAY":
        if not revision or revision in {NO_REVISION, UNKNOWN, "DATA_REVISION_UNKNOWN"}:
            raise CacheIdentityError("HISTORICAL_PIT_DISPLAY 需要可信 data_revision")
        if not identity.known_at:
            raise CacheIdentityError("HISTORICAL_PIT_DISPLAY 需要 known_at")
        if not identity.pit_policy_version:
            raise CacheIdentityError("HISTORICAL_PIT_DISPLAY 需要 pit_policy_version")
        if identity.price_domain in {UNKNOWN, "SYNTHETIC_RETURN_CHAIN", ""}:
            raise CacheIdentityError("HISTORICAL_PIT_DISPLAY 需要可信价格域")
    if mode in HISTORICAL_MODES and not revision:
        revision = NO_REVISION

    payload = {
        "schema_version": identity.schema_version,
        "endpoint_id": identity.endpoint_id,
        "query_mode": mode,
        "as_of": str(identity.as_of) if identity.as_of else None,
        "known_at": identity.known_at,
        "data_revision": revision or "CURRENT",
        "price_domain": identity.price_domain,
        "pit_policy_version": identity.pit_policy_version,
        "universe_revision": identity.universe_revision,
        "stock_code": identity.stock_code,
        "params": identity.params,
        "timezone": identity.timezone_name,
    }
    digest = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
    return f"{SCHEMA_VERSION}:{digest}"


def validate_cached_entry(entry: dict | None, identity: HistoricalApiCacheIdentity) -> dict:
    """校验缓存条目；不匹配/损坏 → 视为 miss。"""
    if not entry:
        return {"valid": False, "flags": ["CACHE_MISS"]}
    flags: list[str] = []
    if entry.get("schema_version") != identity.schema_version:
        flags.append("SCHEMA_VERSION_MISMATCH")
    expected = build_historical_api_cache_key(identity)
    if entry.get("key") != expected:
        flags.append("CACHE_KEY_MISMATCH")
    if entry.get("query_mode") != identity.query_mode:
        flags.append("QUERY_MODE_MISMATCH")
    if identity.query_mode == "HISTORICAL_PIT_DISPLAY" and entry.get("data_revision") in {None, NO_REVISION}:
        flags.append("PIT_ENTRY_WITHOUT_REVISION")
    return {"valid": not flags, "flags": flags}
