"""M6.7.6：运行时 feature flags（全部默认关闭）。

只读环境变量，不做任何 I/O；生产未显式开启时行为与 M6.7.5 完全一致。

- `M676_SCHEDULER_PERSISTENCE=1`：允许 scheduler 使用 durable job store（仅试验）；
- `M676_API_GATEWAY_SHADOW=1`：API 路由执行 Gateway shadow 诊断；
- `M676_API_CACHE_IDENTITY=1`：展示缓存使用 M6.7.5 的 11 维身份（默认关闭，
  由 B6 逐端点评估后启用；关闭时保持既有缓存键）。
"""

from __future__ import annotations

import os

TRUTHY = frozenset({"1", "true", "yes", "on"})


def _flag(name: str, env: dict | None = None) -> bool:
    source = os.environ if env is None else env
    return str(source.get(name, "")).strip().lower() in TRUTHY


def scheduler_persistence_enabled(env: dict | None = None) -> bool:
    return _flag("M676_SCHEDULER_PERSISTENCE", env)


def api_gateway_shadow_enabled(env: dict | None = None) -> bool:
    return _flag("M676_API_GATEWAY_SHADOW", env)


def api_cache_identity_enabled(env: dict | None = None) -> bool:
    return _flag("M676_API_CACHE_IDENTITY", env)
