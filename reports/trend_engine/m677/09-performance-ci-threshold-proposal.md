# M6.7.7 B9：性能门槛提案（warning-first）

## 1. 可进入门槛的基准

只对 **STABLE** 且操作量级 ≥ 1µs 的项提案：

| 基准 | 基线 median | 建议 warning 阈值（p95） | 说明 |
| --- | --- | --- | --- |
| `shadow_evaluate_156` | 0.0104ms | 0.032ms | shadow 单端点评估（156 轮转） |
| `cache_identity` | 0.0073ms | 0.022ms | 11 维身份构造 |
| `ledger_register` | 14.03ms | 33.0ms | append + fsync |
| `hmac_sign` | 0.0030ms | 0.0057ms | 合成 key |
| `hmac_verify` | 0.0032ms | 0.0060ms | 合成 key |
| `status_mapping` | 0.0366ms | 0.105ms | 23 状态序列化 |

阈值 = 5 sessions 的最坏 p95 × 1.5，作为 warning 上界，不做硬失败。

## 2. 只报告、不设门槛

| 项 | 原因 |
| --- | --- |
| `cache_hit` / `cache_miss` | 0.2µs 量级，低于 Windows 计时器分辨率 |
| `scheduler_cycle` | 中位数稳定但 p95/p50 3.16，DB 尾部延迟 |
| `scheduler_recovery_scan` | p95/p50 3.49 |
| `ledger_verify` | p95/p50 4.94 |

## 3. 实施规则

1. 环境不同（OS/Python/SQLite/CPU）→ 不比较，标 `INCONCLUSIVE`；
2. 只对 p95 发出 warning，不阻断合并；
3. 连续 3 次运行稳定后才允许升级为 soft-fail；
4. 任何门槛都不得以关闭 revision、签名校验、事务为代价；
5. 原始样本随报告保存，允许复查。

## 4. 当前状态

- 本轮只生成提案，不修改 CI 配置；
- 不宣称任何性能提升；
- 不将 disposable 数字外推为生产容量。
