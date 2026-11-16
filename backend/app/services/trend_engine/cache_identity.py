"""研究缓存身份：缓存键必须包含数据库、代码、参数与数据版本。

M6.2 遗留问题：特征缓存只有一个文件名（`attribution.json`），无法证明缓存对应哪份数据/代码。
本模块提供纯函数生成确定性缓存键，供未来的特征缓存使用；不改变现有缓存文件。
"""

from __future__ import annotations

import hashlib
import json


class CacheIdentityError(ValueError):
    """缓存身份不完整时抛出。"""


def build_cache_key(
    *,
    db_sha256: str,
    code_sha: str,
    params: dict,
    data_version: str,
    extra: dict | None = None,
) -> str:
    """生成确定性缓存键。

    四个必填维度任一为空 / 非法 → 拒绝，避免「只按模型名缓存」的旧问题。
    """
    for name, value in (("db_sha256", db_sha256), ("code_sha", code_sha), ("data_version", data_version)):
        if not isinstance(value, str) or not value.strip():
            raise CacheIdentityError(f"{name} 不能为空")
    if not isinstance(params, dict) or not params:
        raise CacheIdentityError("params 必须是非空字典")

    payload = {
        "db_sha256": db_sha256.strip().upper(),
        "code_sha": code_sha.strip().lower(),
        "params": params,
        "data_version": data_version.strip(),
        "extra": extra or {},
    }
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"m63:{digest}"


# ---------------------------------------------------------------- M6.7.1

#: 特征缓存必须携带的身份字段；缺失即 fail closed，不缓存。
REQUIRED_IDENTITY_FIELDS = (
    "price_domain",
    "data_revision",
    "algorithm_version",
    "pit_policy_version",
)

OPTIONAL_IDENTITY_FIELDS = (
    "provider",
    "dataset",
    "schema_version",
    "adjustment_type",
    "factor_version",
    "factor_base_date",
    "universe_revision",
    "sector_taxonomy_version",
    "as_of_date",
    "known_at",
)

ALLOWED_PRICE_DOMAINS = {"RAW", "VERIFIED_QFQ", "VERIFIED_HFQ", "SYNTHETIC_RETURN_CHAIN"}


def build_feature_cache_key(
    *,
    db_sha256: str,
    code_sha: str,
    params: dict,
    price_domain: str,
    data_revision: str,
    algorithm_version: str,
    pit_policy_version: str,
    **optional: str | None,
) -> str:
    """特征缓存键：价格域 / 数据版本 / 算法版本 / PIT 策略缺一不可。

    `UNKNOWN` 价格域不允许缓存——否则会把口径不明的数据扩散到后续计算。
    """
    required = {
        "price_domain": price_domain,
        "data_revision": data_revision,
        "algorithm_version": algorithm_version,
        "pit_policy_version": pit_policy_version,
    }
    for name, value in required.items():
        if not isinstance(value, str) or not value.strip():
            raise CacheIdentityError(f"{name} 不能为空")
    if price_domain not in ALLOWED_PRICE_DOMAINS:
        raise CacheIdentityError(f"价格域不可缓存：{price_domain}")
    for name, value in (("db_sha256", db_sha256), ("code_sha", code_sha)):
        if not isinstance(value, str) or not value.strip():
            raise CacheIdentityError(f"{name} 不能为空")
    if not isinstance(params, dict) or not params:
        raise CacheIdentityError("params 必须是非空字典")

    identity = dict(required)
    for name in OPTIONAL_IDENTITY_FIELDS:
        identity[name] = optional.get(name)
    unknown_optional = [name for name in optional if name not in OPTIONAL_IDENTITY_FIELDS]
    if unknown_optional:
        raise CacheIdentityError(f"未登记的身份字段：{sorted(unknown_optional)}")

    payload = {
        "db_sha256": db_sha256.strip().upper(),
        "code_sha": code_sha.strip().lower(),
        "params": params,
        "identity": identity,
    }
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"m671:{digest}"
