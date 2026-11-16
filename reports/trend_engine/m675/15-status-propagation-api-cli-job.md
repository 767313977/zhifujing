# M6.7.5 B15：状态传播与可观测性

实现：`status_codes.diagnostic_id` / 既有 `diagnostic_summary` / `cli_contract` /
`scheduler_temporal` / `historical_read_gateway`
测试：`tests/test_m675_status_propagation.py`（8 项）
矩阵：`15-observability-correlation-matrix.csv`

## 1. 状态清单

- `STATUS_REGISTRY`：15 个登记状态；
- `STATUS_CATEGORIES`：17 个字符串（含仅分类的 AUTHORIZATION_REQUIRED / PARAMETER_ERROR）；
- 6 类故障 + 本轮新增 `NOT_ELIGIBLE`（准入拒绝）。

## 2. 传播规则

| 层 | 规则 |
| --- | --- |
| API shadow | 状态在 PolicyDecision 中保留；未登记 fail closed；不改变响应 |
| CLI | 类型映射退出码；未登记 ≠ 0；stderr 结构化 |
| Scheduler | PARTIAL=3、FAILED=6；失败不成功 |
| Artifact | manifest 失败 → 完整性 6 |
| Cache | 身份不完整 → miss/no-cache |
| Data revision | 缺行/损坏 → unverifiable |

## 3. 诊断 ID

`diagnostic_id(request_id, endpoint_id, status)` → `diag-<16 hex>`，
可关联 request → service → cache → revision → artifact；不输出路径/密钥。

## 4. 日志脱敏

- `diagnostic_summary` 只输出状态/分类/retryable/next_action；
- 测试断言不含 `C:\`、`/home/`、`token`；
- 新模块无 Bearer/私钥字面量（B16 覆盖）。

## 5. 未做

- 未接入分布式 tracing（需要部署配置）；
- 未改 API 响应头/字段。
