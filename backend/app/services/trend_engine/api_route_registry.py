"""M6.7.7 B6：API route registry 合并层（静态盘点 + 运行时专有路由）。

背景：M6.7.5 的 AST 盘点只扫描 `backend/app/api/*.py`，且只识别接收者为字面量
`router` 的装饰器；因此漏掉：

- `main.py` 里用 `@app.get/@app.head` 注册的 `/api/health`、`/api/ready`；
- `market.py` 里用 `sentiment_router.get` 注册的 `/api/market/sentiment/next-day`。

本模块把 4 个运行时专有路由显式登记（带 reason code 与 owner），
其余仍以 `api_endpoint_inventory.API_ENDPOINT_CLASSIFICATION` 为唯一权威；
未登记 id 继续返回 `UNKNOWN_UNVERIFIED`（fail closed）。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.services.trend_engine.api_endpoint_inventory import API_ENDPOINT_CLASSIFICATION

CURRENT_SNAPSHOT_ONLY = "CURRENT_SNAPSHOT_ONLY"
UNKNOWN_UNVERIFIED = "UNKNOWN_UNVERIFIED"


@dataclass(frozen=True)
class RuntimeOnlyEndpoint:
    endpoint_id: str
    classification: str
    reason_code: str
    owner: str
    path: str
    methods: tuple[str, ...]


RUNTIME_ONLY_ENDPOINTS: dict[str, RuntimeOnlyEndpoint] = {
    "main.health": RuntimeOnlyEndpoint(
        "main.health",
        CURRENT_SNAPSHOT_ONLY,
        "OPERATIONAL_HEALTH",
        "backend/app/main.py",
        "/api/health",
        ("GET",),
    ),
    "main.health_head": RuntimeOnlyEndpoint(
        "main.health_head",
        CURRENT_SNAPSHOT_ONLY,
        "OPERATIONAL_HEALTH_HEAD",
        "backend/app/main.py",
        "/api/health",
        ("HEAD",),
    ),
    "main.ready": RuntimeOnlyEndpoint(
        "main.ready",
        CURRENT_SNAPSHOT_ONLY,
        "OPERATIONAL_READINESS",
        "backend/app/main.py",
        "/api/ready",
        ("GET",),
    ),
    "market.sentiment_next_day_view": RuntimeOnlyEndpoint(
        "market.sentiment_next_day_view",
        CURRENT_SNAPSHOT_ONLY,
        "AUXILIARY_ROUTER_RECEIVER",
        "backend/app/api/market.py",
        "/api/market/sentiment/next-day",
        ("GET",),
    ),
}

#: 明确排除在 API inventory 之外的路由（当前为空；新增必须带 reason code）。
EXCLUDED_ROUTES: dict[str, str] = {}


def classify_endpoint_id(endpoint_id: str) -> str:
    recorded = API_ENDPOINT_CLASSIFICATION.get(endpoint_id)
    if recorded is not None:
        return recorded
    runtime_only = RUNTIME_ONLY_ENDPOINTS.get(endpoint_id)
    if runtime_only is not None:
        return runtime_only.classification
    return UNKNOWN_UNVERIFIED


def registered_endpoint_ids() -> set[str]:
    return set(API_ENDPOINT_CLASSIFICATION) | set(RUNTIME_ONLY_ENDPOINTS)


def reason_for(endpoint_id: str) -> str:
    if endpoint_id in API_ENDPOINT_CLASSIFICATION:
        return "STATIC_API_INVENTORY"
    runtime_only = RUNTIME_ONLY_ENDPOINTS.get(endpoint_id)
    return runtime_only.reason_code if runtime_only is not None else "UNREGISTERED"


def route_parity(runtime_ids: set[str]) -> dict:
    """静态 + runtime-only 注册表与运行时路由表对账。"""
    registered = registered_endpoint_ids()
    return {
        "registered": sorted(registered),
        "runtime": sorted(runtime_ids),
        "runtime_not_registered": sorted(runtime_ids - registered),
        "registered_not_runtime": sorted(registered - runtime_ids),
        "excluded": dict(EXCLUDED_ROUTES),
        "valid": not (runtime_ids - registered) and not EXCLUDED_ROUTES,
    }
