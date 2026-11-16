# M6.7.4 B11：质量状态、监控和异常处理全链路

## 1. 状态字典

`trend_engine/status_codes.py` 已登记：PASS / PARTIAL / NON_PIT_EXPLORATORY /
IN_COVERAGE / PRICE_DOMAIN_UNKNOWN / PRICE_DOMAIN_UNAVAILABLE / PIT_UNVERIFIED /
NOT_BACKTEST_ELIGIBLE / OUTSIDE_COVERAGE / NO_COVERAGE_DATA /
CACHE_IDENTITY_INCOMPLETE / DATA_REVISION_UNKNOWN / VOLUME_MISSING /
AMOUNT_MISSING / DATA_QUALITY_INVALID，以及本轮新增：
AUTHORIZATION_REQUIRED / PARAMETER_ERROR。

每条含：含义、是否可重试、能否正式出报告、能否缓存、下一步。

## 2. 故障分类与退出码

| 分类 | 状态 | 退出码 |
| --- | --- | --- |
| OK | PASS / IN_COVERAGE | 0 |
| NON_RETRYABLE_DATA_GAP | PIT_UNVERIFIED / NOT_BACKTEST_ELIGIBLE / OUTSIDE_COVERAGE / NO_COVERAGE_DATA / PARTIAL / EXPLORATORY | 2 |
| DATA_INTEGRITY_FAILURE | DATA_QUALITY_INVALID | 3 |
| AUTHORIZATION_REQUIRED | AUTHORIZATION_REQUIRED | 4 |
| RETRYABLE_TRANSIENT | CACHE_IDENTITY_INCOMPLETE / DATA_REVISION_UNKNOWN / VOLUME_MISSING / AMOUNT_MISSING | 5 |
| PARAMETER_ERROR | PARAMETER_ERROR | 6 |

未登记状态 → 按 `NON_RETRYABLE_DATA_GAP`（退出码 2），绝不能映射成 0。

**注意**：`exit_code_for` 是统一契约；本轮没有改两个既有 CLI 的 SystemExit 行为
（避免改变已验收的 CLI 语义），新脚本/任务应使用该函数。矩阵的 `cli_exit`
列表示契约值。

## 3. 传播矩阵

`11-status-propagation-matrix.csv` 覆盖：service return、CLI exit、job result、
API internal、log、report JSON、CSV export、retry 行为。

关键规则：

- 可重试暂时故障（cache/revision/量额缺失）→ 走 no-cache 或降级，不冒充成功；
- 不可重试数据缺口（PIT/universe/coverage）→ 阻断正式报告；
- 需要授权 → 4，不得自动重试；
- 参数错误 → 6；
- 数据完整性失败 → 3，不写缓存/不写正式产物。

## 4. 诊断摘要

`diagnostic_summary(statuses, context=...)` 只输出状态、分类、retryable、
formal_report_allowed、next_action；不输出 token、绝对路径、供应商原始数据。

## 5. 测试

`tests/test_m674_status_end_to_end.py`（9 项）：

- 12 个必需状态全部登记且非 OK；
- 未登记状态不得成功；
- 六类退出码；
- retryable 与非 retryable 分离；
- 最差状态传播；
- 诊断摘要不含路径/token；
- 只有 PASS / IN_COVERAGE 允许正式报告；
- `BacktestResult.research_eligibility` 经 JSON 序列化后状态保留；
- `pit_guard` 返回的状态与字典一致。

## 6. 未做

- 未改 API 响应体/HTTP 状态（公开 API 冻结）；
- 未给既有 CLI 统一退出码（需单独兼容性评审）。
