# M6.7.7 B9：Benchmark Harness v2

- 单 session：`scripts/m677_performance_harness.py`
- 跨 session：`scripts/m677_performance_runner.py --sessions 5 --iterations 200`
- 结果：
  - `08-performance-repeatability-results.csv`
  - `08-performance-raw-samples.json`（每项 5×200 原始样本）
  - `09-performance-stable-candidates.csv`
- 标签：`DISPOSABLE_BENCHMARK_ONLY`

## 1. 覆盖

| 类别 | 基准 |
| --- | --- |
| API shadow | `shadow_evaluate_156` |
| cache | `cache_identity`、`cache_hit`、`cache_miss` |
| scheduler | `scheduler_cycle`（enqueue+claim+succeed）、`scheduler_recovery_scan` |
| artifact | `ledger_register`、`ledger_verify`、`hmac_sign`、`hmac_verify` |
| status / CLI | `status_mapping`、`cli_typed_result` |

## 2. 与 v1 的差异

| 项 | v1（M6.7.6） | v2（本轮） |
| --- | --- | --- |
| 进程模型 | 单进程连续采样 | 5 个独立进程 session |
| setup | 与测量混合 | 测量外，warm-up 20 次 |
| 统计 | mean/stdev/p50/p95/p99 | median/MAD/CV + p95/p50 |
| 原始样本 | 无 | 全量 JSON |
| 判定 | CV>0.5 或 p95/p50>3 | CV>0.15 或 p95/p50>3（更严格） |
| 冷/热 | 全部 warm | 全部 warm（cold 仍未测） |

## 3. 结果

- 12 项中 **9 项 STABLE、3 项 INCONCLUSIVE**；
- INCONCLUSIVE：`scheduler_cycle`、`scheduler_recovery_scan`、`ledger_verify`
  （中位数稳定，尾延迟 p95/p50 3.16 / 3.49 / 4.94）；
- 亚微秒项（`cache_hit`/`cache_miss`）虽判定 STABLE，但**不进入 CI 门槛**
  （低于计时器分辨率）。

## 4. 限制

- 单机、单 worker、warm；
- 未测 cold start、跨机器、生产负载；
- 未关闭系统安全/索引服务；
- 不声称性能提升。
