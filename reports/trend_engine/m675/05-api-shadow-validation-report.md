# M6.7.5 B5：API Shadow Validation

实现：`historical_read_gateway.shadow_evaluate`（只返回判断）
测试：`tests/test_m675_api_endpoint_shadow_validation.py`（6 项）
契约测试矩阵：`05-api-endpoint-contract-tests.csv`（156 行）

## 1. 覆盖

- B2 盘点出的 **156** 个端点全部注册并执行 shadow；
- 每个端点输出 mode / status / allowed / pit_verified / formal_report_allowed /
  diagnostics / reasons；
- 全部端点 `response_changed=False`、`formal_report_allowed=False`。

## 2. 结果

| 模式 | 数量 | 状态 |
| --- | --- | --- |
| `HISTORICAL_RAW_DISPLAY` | 50 | ALLOWED（非 PIT） |
| `CURRENT_SNAPSHOT_ONLY` | 106 | ALLOWED |
| 其它 | 0 | — |

## 3. 兼容性

- Shadow 未接入 API 路由；
- 测试断言 `backend/app/api/*.py` 不含 gateway 引用；
- 因此对外响应、HTTP status、默认行为零变化；
- 若未来接入并改变行为，必须标记 `WAITING_USER_AUTHORIZATION`（见 B14）。

## 4. 误分类检查

- 50 个历史端点全部 `pit_verified=False`；
- 106 个当前端点不因无日期参数而被误标历史；
- 没有端点被标为 `HISTORICAL_PIT_DISPLAY`（当前无 PIT 证据）。
