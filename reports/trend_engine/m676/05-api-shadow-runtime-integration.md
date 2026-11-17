# M6.7.6 B5：API Gateway Shadow Runtime 接线

- 实现：`backend/app/api/shadow_gateway.py` + `backend/app/main.py` 注册中间件
- 注册表：`backend/app/services/trend_engine/api_endpoint_inventory.py`（由 M6.7.5 盘点生成）
- 测试：`tests/test_m676_api_shadow_runtime.py`（**12 passed**）
- 覆盖：`05-api-shadow-route-coverage.csv`（156 行，逐端点）
- 开关：`M676_API_GATEWAY_SHADOW`，默认关闭

## 1. 接线方式

采用**纯 ASGI 中间件**（不是 `BaseHTTPMiddleware`）：

1. 请求先完整经过业务栈并发出响应；
2. 响应结束后读取 `scope["route"]` 得到实际命中的路由；
3. 用 `route_endpoint_id` 得到 `module.function` 形式的 endpoint_id；
4. 从盘点注册表取分类；
5. 从 query string 提取日期参数与 as_of；
6. 调 `historical_read_gateway.evaluate_policy`；
7. 写诊断（默认 logger，可注入 sink）。

选择理由：中间件不进入 handler 调用栈，不参与依赖注入，也无法短路响应；
即使诊断代码抛异常，也只落在最外层 `except`，业务响应已经发送完毕。

## 2. 分类与覆盖

| 分类 | 数量 | 说明 |
| --- | --- | --- |
| `CURRENT_SNAPSHOT_ONLY` | 106 | 无历史日期参数 |
| `HISTORICAL_RAW_DISPLAY` | 50 | 有日期参数；仍为 RAW，未升级 PIT |
| `UNKNOWN_UNVERIFIED` | 4（运行时额外） | `main.health`、`main.health_head`、`main.ready`、`market.sentiment_next_day_view`；不在盘点快照内，fail closed |

- 盘点 156 个 endpoint_id **全部**能在运行时解析到路由（`set(registry) <= runtime_ids`）；
- 运行时多出的 4 个 id 在测试中**逐一列出**，新增任何未登记路由都会让
  `test_runtime_routes_are_covered_and_drift_is_detected` 失败；
- 分类数量不是硬编码的断言来源：测试从 CSV 与注册表比较，历史端点计数 50 是
  盘点结果而非 `if count == 156` 之类的魔法数。

## 3. 不变量

| 不变量 | 证据 |
| --- | --- |
| 默认关闭零副作用 | `test_flag_off_emits_nothing` |
| 响应/状态/头不变 | `test_response_and_headers_unchanged_when_enabled` 整三元组相等 |
| 不修改 body | ASGI 中间件只读 `scope`，`send_wrapper` 原样转发 |
| 不阻断请求 | 先 `await self.app(...)`，后评估 |
| 不生成正式 artifact | `formal_report_allowed` 恒为 False |
| RAW 不升级 PIT | 50 个历史端点 `pit_verified=False`，diagnostics 含 `NON_PIT_RAW_HISTORY` |
| 未登记端点 fail closed | 合成路由 → `UNKNOWN_UNVERIFIED` |
| 策略异常隔离 | `test_policy_exception_does_not_change_response` |
| 诊断 sink 异常隔离 | `test_sink_exception_does_not_change_response` |
| 无 token/路径泄漏 | `test_diagnostic_has_no_path_or_secret_leak` |
| malformed date 不抛 | `MALFORMED_DATE` + `BLOCKED`（RAW 无 as_of 不得放行） |
| current-only 携带历史参数被识别 | `HISTORICAL_QUERY_UNSUPPORTED` → `ALLOWED_DEGRADED` |
| diagnostic_id 稳定 | 由 endpoint_id + mode + status 派生 |

## 4. 诊断记录字段

```
endpoint_id, mode, status, allowed, formal_report_allowed, pit_verified,
diagnostics[], reasons[], shadow, response_changed, http_status, duration_ms,
historical_param_present, as_of, flags[], diagnostic_id
```

不含：完整 URL、query 原文、token、用户身份、数据库路径、payload。

## 5. 已知限制

1. 只对 `scope["route"]` 存在的请求评估；404/未匹配路径不产生记录；
2. 未解析 FastAPI 依赖内部动态生成的日期（当前仓库不存在该模式）；
3. 对 POST body 中的日期字段不解析（盘点中 50 个历史端点均为 query 参数）；
4. 诊断写日志而非持久化表，生产若要审计需另接 sink（属于授权范围）。

## 6. 授权边界

| 项 | 计数 |
| --- | --- |
| 公开 API 响应/状态/头变化 | 0 |
| Gateway 强制拦截 | 0（仍 shadow-only） |
| 生产配置修改 | 0 |
| 真实请求/供应商调用 | 0 |
