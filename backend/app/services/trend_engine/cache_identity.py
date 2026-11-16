"""研究缓存身份：缓存键必须包含数据库、代码、参数与数据版本。

M6.2 遗留问题：特征缓存只有一个文件名（`attribution.json`），无法证明缓存对应哪份数据/代码。
本模块提供纯函数生成确定性缓存键，供未来的特征缓存使用；不改变现有缓存文件。
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path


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


# ---------------------------------------------------------------- M6.7.2 接线

#: 生产进程内缓存当前只消费合成收益链；显式写出，禁止用 "latest" 之类占位。
SYNTHETIC_PRICE_DOMAIN = "SYNTHETIC_RETURN_CHAIN"
#: 严格 PIT 策略版本。修改 PIT 语义/边界时必须升。
PIT_POLICY_VERSION = "pit-1"
#: 缓存身份不可用（revision 表未安装 / 库身份不可确定）。
DATA_REVISION_UNKNOWN = "DATA_REVISION_UNKNOWN"


class CacheIdentityUnavailable(RuntimeError):
    """无法取得可信身份：调用方必须走 no-cache 路径，不得伪造版本。"""


def synthetic_key_parts(
    consumer: str,
    algorithm_version: str,
    *,
    pit_policy_version: str = PIT_POLICY_VERSION,
) -> tuple[str, str, str, str]:
    """进程内缓存键追加的语义三元组（消费方 / 价格域 / 算法 / PIT）。"""
    for name, value in (("consumer", consumer), ("algorithm_version", algorithm_version)):
        if not isinstance(value, str) or not value.strip():
            raise CacheIdentityError(f"{name} 不能为空")
    return (consumer, SYNTHETIC_PRICE_DOMAIN, algorithm_version, pit_policy_version)


@lru_cache(maxsize=1)
def code_sha() -> str:
    """趋势引擎代码指纹：`trend_engine/*.py` + `patterns.py` 的内容哈希。

    只算一次；用于缓存键，避免「代码变了、缓存还命中」。
    """
    root = Path(__file__).resolve().parent
    files = sorted(root.glob("*.py")) + [root.parent / "patterns.py"]
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def resolve_db_identity(session) -> str:
    """从 `data_revision` 读取库身份 + 各域 revision，返回稳定 token。

    未安装 / 身份不可确定 → `CacheIdentityUnavailable`（fail closed）。
    不使用文件 mtime 或 `MAX(trade_date)` 冒充版本。
    """
    from app.services import data_revision  # 延迟导入，避免模块级循环

    state = data_revision.status(session)
    if not state.ready:
        raise CacheIdentityUnavailable(f"{DATA_REVISION_UNKNOWN}: {getattr(state, 'reason', '')}")
    payload = json.dumps(
        {"identity": state.identity, "version": state.version},
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()


def build_guarded_feature_key(
    session,
    *,
    params: dict,
    price_domain: str,
    algorithm_version: str,
    pit_policy_version: str = PIT_POLICY_VERSION,
    **optional: str | None,
) -> str:
    """生产特征缓存键：库身份 / 代码指纹 / 价格域 / 算法 / PIT 缺一不可。

    身份不可用或参数非法 → 抛 `CacheIdentityUnavailable` / `CacheIdentityError`，
    调用方必须走 no-cache，不得写可复用条目。
    """
    try:
        db_identity = resolve_db_identity(session)
    except CacheIdentityUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 - revision 读取失败一律视为身份不可用
        raise CacheIdentityUnavailable(f"{DATA_REVISION_UNKNOWN}: {exc}") from exc
    return build_feature_cache_key(
        db_sha256=db_identity,
        code_sha=code_sha(),
        params=params,
        price_domain=price_domain,
        data_revision=db_identity,
        algorithm_version=algorithm_version,
        pit_policy_version=pit_policy_version,
        **optional,
    )
