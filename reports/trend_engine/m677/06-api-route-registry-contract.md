# M6.7.7 B6：API Route Registry 契约（156 + 4 闭环）

- 合并层：`backend/app/services/trend_engine/api_route_registry.py`
- 对账脚本：`scripts/m677_route_reconciliation.py`
- 结果：`06-api-route-static-runtime-reconciliation.csv`（160 行）
- 测试：`tests/test_m677_api_route_parity.py`（10 passed）

## 1. 最终数字

| 项 | 数量 |
| --- | --- |
| 静态 AST 路由 | **160** |
| 运行时路由 | **160** |
| 静态/运行时差集 | **0 / 0** |
| `UNKNOWN_UNVERIFIED` | **0** |
| `HISTORICAL_RAW_DISPLAY` | 50 |
| `CURRENT_SNAPSHOT_ONLY` | 110 |

M6.7.5 的 156 是“只扫描 `api/*.py` 且装饰器接收者为 `router`”的结果；
本轮把扫描范围扩到 `*_router` 与 `main.py` 的 `app`，并显式登记 4 个
运行时专有路由。

## 2. 4 个路由的归类

| endpoint_id | 路径 | 归类 | reason code | owner |
| --- | --- | --- | --- | --- |
| `main.health` | `/api/health` GET | CURRENT_SNAPSHOT_ONLY | `OPERATIONAL_HEALTH` | `main.py` |
| `main.health_head` | `/api/health` HEAD | CURRENT_SNAPSHOT_ONLY | `OPERATIONAL_HEALTH_HEAD` | `main.py` |
| `main.ready` | `/api/ready` GET | CURRENT_SNAPSHOT_ONLY | `OPERATIONAL_READINESS` | `main.py` |
| `market.sentiment_next_day_view` | `/api/market/sentiment/next-day` GET | CURRENT_SNAPSHOT_ONLY | `AUXILIARY_ROUTER_RECEIVER` | `api/market.py` |

归类依据：

- health/ready 不读研究数据、无日期参数，属运维探活；
- next-day 只有 `days/group/metric`，无历史日期参数，属 current snapshot；
- 均不进入 HistoricalReadGateway 的历史策略；只作为 current 记录。

## 3. 为什么 AST 盘点漏计

| 原因 | 影响 |
| --- | --- |
| 只遍历 `backend/app/api/*.py` | `main.py` 的 3 个路由不在范围 |
| 只认 `receiver == "router"` | `sentiment_router` 被跳过 |
| 未过滤 `@app.middleware` / `exception_handler` | 旧扫描会误收非 HTTP 路由（本轮脚本已过滤） |

## 4. 可检测性

- `tests/test_m677_api_route_parity.py::test_static_ast_matches_runtime_table`：
  静态 AST 与运行时表必须逐 id 相等；
- `test_new_route_would_be_detected_as_drift`：模拟新增未登记 id → `valid=False`；
- `test_static_scan_ignores_middleware_and_exception_handlers`：防止再次误收；
- `EXCLUDED_ROUTES` 当前为空；新增排除必须带 reason code（契约约束）。

## 5. 未改变行为

- 只新增 registry 与 shadow 分类，不改任何 handler、response、status；
- 运行时 `classify_endpoint` 对未登记 id 仍返回 `UNKNOWN_UNVERIFIED`；
- shadow 仍默认关闭、无 enforcement。
