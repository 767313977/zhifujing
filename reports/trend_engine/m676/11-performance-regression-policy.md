# M6.7.6 B11：性能回归策略

## 1. 原则

1. **正确性优先**：任何回归门槛都不得以关闭 revision 校验、跳过签名验证、
   跳过 scheduler 事务为代价。
2. 只有 `status=STABLE` 的基准才进入 CI 门槛；`INCONCLUSIVE` 只记录，不阻断。
3. 比较必须同环境（同 OS / Python / SQLite / rounds / iterations / fixture）。
4. 不宣称“优化百分比”，除非有连续 3 次同环境稳定基线。

## 2. 门槛

| 基准 | 门槛 | 说明 |
| --- | --- | --- |
| `route_inventory_validation` | p95 回归 ≤ +100% | 全量分类遍历 |
| `cache_identity_build` | p95 回归 ≤ +50% | 身份构造 |
| `scheduler_recovery_scan` | p95 回归 ≤ +100% | 空扫描 |
| `ledger_verify` | p95 回归 ≤ +100% | 已登记查询 |
| `status_mapping_all` | p95 回归 ≤ +100% | 23 状态序列化 |
| 其余 INCONCLUSIVE | 仅 warning | 噪声项 |

当同一基准连续 3 次稳定运行后才写入 CI；当前只建立基线，不启用硬门槛。

## 3. 禁止的“优化”

- 不允许为性能跳过 `HistoricalApiCacheIdentity` 的 revision / PIT 检查；
- 不允许为性能在 revision 不可用时启用跨请求缓存；
- 不允许跳过 artifact 签名验证；
- 不允许把 scheduler 三个事务合并成非原子写；
- 不允许为性能删除 replay ledger 的链校验。

## 4. 运行方式

```bash
python scripts/m676_performance_baseline.py --rounds 5 --iterations 100
```

产物：`11-performance-results.csv`、`11-performance-environment.json`。

回归判定脚本（未来 CI）：

1. 读取基线 CSV 与本次 CSV；
2. 只比较 status=STABLE 的项；
3. 环境字段不一致 → `INCONCLUSIVE` 并跳过；
4. 超门槛 → 失败并附 p50/p95 对比。

## 5. 本轮结论

- 基线已建立（M6.7.5 `BASELINE_UNAVAILABLE` 已解决）；
- 未启用硬门槛；
- 未做任何以性能为名的正确性妥协。
