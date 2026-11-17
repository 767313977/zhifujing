"""M6.7.6 B6：API 展示缓存运行时身份（把 M6.7.5 的 11 维身份接到真实缓存）。

用途：给进程内展示缓存（patterns / etf / admin 等）提供统一的键与值信封。

规则：

- 键复用 `HistoricalApiCacheIdentity`（endpoint / query_mode / as_of / known_at /
  revision / 价格域 / PIT / universe / 参数 / 时区 / schema）；
- current snapshot 与历史模式**不共享**键；
- 数据集可用「最新数据日」等 fingerprint 参与键（revision 不可得时的替代证据，
  但**不得**被描述为 data_revision）；
- 值必须是带 schema/版本信封的 dict，旧格式或 schema 不符 → 视为 miss；
- TTL 只负责过期，不替代版本身份。
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from app.services.trend_engine.historical_api_cache import (
    SCHEMA_VERSION as IDENTITY_SCHEMA_VERSION,
    HistoricalApiCacheIdentity,
    build_historical_api_cache_key,
)

CACHE_VALUE_SCHEMA = "m676-cache-value-1"
CURRENT_SNAPSHOT_ONLY = "CURRENT_SNAPSHOT_ONLY"
HISTORICAL_RAW_DISPLAY = "HISTORICAL_RAW_DISPLAY"
PRICE_DOMAIN_RAW_DISPLAY = "RAW_DISPLAY"
DATASET_FINGERPRINT_KEY = "_dataset_fingerprint"


class CacheEnvelopeError(ValueError):
    """缓存值信封非法。"""


def display_cache_key(
    endpoint_id: str,
    params: dict,
    *,
    query_mode: str = CURRENT_SNAPSHOT_ONLY,
    as_of: date | None = None,
    dataset_fingerprint: str | None = None,
    price_domain: str = PRICE_DOMAIN_RAW_DISPLAY,
    data_revision: str | None = None,
    timezone_name: str = "Asia/Shanghai",
) -> str:
    """展示缓存键；`dataset_fingerprint` 进入 params，不冒充 data_revision。"""
    merged = dict(params)
    if dataset_fingerprint:
        merged[DATASET_FINGERPRINT_KEY] = str(dataset_fingerprint)
    identity = HistoricalApiCacheIdentity(
        endpoint_id=endpoint_id,
        query_mode=query_mode,
        as_of=as_of,
        data_revision=data_revision,
        price_domain=price_domain,
        params=merged,
        timezone_name=timezone_name,
    )
    return build_historical_api_cache_key(identity)


def identity_schema_version() -> str:
    return IDENTITY_SCHEMA_VERSION


def wrap_cache_value(key: str, value, *, query_mode: str, now: datetime | None = None) -> dict:
    moment = now or datetime.now(timezone.utc)
    return {
        "schema_version": CACHE_VALUE_SCHEMA,
        "key": key,
        "query_mode": query_mode,
        "stored_at": moment.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "value": value,
    }


def unwrap_cache_value(entry, *, key: str, query_mode: str) -> tuple[bool, object]:
    """返回 (valid, value)；任何不匹配都当作 miss，不猜测、不迁移旧值。"""
    if not isinstance(entry, dict):
        return False, None
    if entry.get("schema_version") != CACHE_VALUE_SCHEMA:
        return False, None
    if entry.get("key") != key:
        return False, None
    if entry.get("query_mode") != query_mode:
        return False, None
    if "value" not in entry:
        return False, None
    return True, entry["value"]


def require_identity_for_pit(data_revision: str | None, known_at: str | None) -> None:
    """PIT 缓存必须同时有 revision 与 known_at；缺失则拒绝写可复用条目。"""
    if not data_revision or data_revision in {"UNKNOWN", "NO_REVISION", "DATA_REVISION_UNKNOWN"}:
        raise CacheEnvelopeError("PIT 缓存需要可信 data_revision")
    if not known_at:
        raise CacheEnvelopeError("PIT 缓存需要 known_at")
