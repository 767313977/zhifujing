# M6.7.6 B11：性能基线

- 脚本：`scripts/m676_performance_baseline.py`
- 环境：`11-performance-environment.json`
- 结果：`11-performance-results.csv`（15 项 × 5 轮 × 100 次 = 每项 500 样本）
- 状态：**BASELINE_ESTABLISHED（M6.7.6）**；不声称任何“提升百分比”

## 1. 环境

| 项 | 值 |
| --- | --- |
| OS | Windows 11 (10.0.26320) |
| Python | 3.13.13 |
| CPU | Intel64 Family 6 Model 197（14 逻辑核） |
| RAM | 31.4 GB |
| SQLite | 3.50.4 |
| worker | 1 |
| fixture | synthetic（无真实供应商 / 研究库） |
| 状态 | warm（进程内缓存已初始化） |
| 命令 | `python scripts/m676_performance_baseline.py --rounds 5 --iterations 100` |
| commit | 基线运行时为 `087d709`（本轮提交前） |

未写入用户名、绝对路径或机器唯一标识。

## 2. 结果摘要

| 基准 | p50 (ms) | p95 (ms) | p99 (ms) | 吞吐 (ops/s) | 判定 |
| --- | --- | --- | --- | --- | --- |
| shadow_evaluate_one_endpoint | 0.0095 | 0.0124 | 0.0234 | 96,939 | INCONCLUSIVE |
| route_inventory_validation | 0.0027 | 0.0028 | 0.0045 | 356,862 | STABLE |
| cache_identity_build | 0.0057 | 0.0063 | 0.0080 | 167,476 | STABLE |
| cache_hit | 0.0002 | 0.0002 | 0.0003 | 5,488,472 | INCONCLUSIVE |
| cache_miss | 0.0001 | 0.0002 | 0.0003 | 8,025,684 | INCONCLUSIVE |
| request_memoization | 0.0001 | 0.0001 | 0.0002 | 14,084,492 | INCONCLUSIVE |
| cache_invalidation | 0.0001 | 0.0001 | 0.0002 | 9,276,436 | INCONCLUSIVE |
| scheduler_enqueue_claim_succeed | 29.8359 | 36.8877 | 235.2681 | 28.1 | INCONCLUSIVE |
| scheduler_recovery_scan | 0.2536 | 0.4491 | 0.5563 | 3,570 | STABLE |
| cli_typed_result | 0.0032 | 0.0037 | 0.0048 | 297,654 | INCONCLUSIVE |
| artifact_hmac_sign | 0.0022 | 0.0024 | 0.0027 | 439,908 | INCONCLUSIVE |
| artifact_hmac_verify | 0.0024 | 0.0028 | 0.0040 | 372,995 | INCONCLUSIVE |
| ledger_register | 9.1380 | 11.0078 | 12.5266 | 90.8 | INCONCLUSIVE |
| ledger_verify | 0.2217 | 0.4582 | 0.5339 | 3,787 | STABLE |
| status_mapping_all | 0.0260 | 0.0426 | 0.0735 | 33,929 | STABLE |

## 3. 解读（只描述事实）

1. **shadow 评估**单端点 p50 ≈ 9.5µs；即使 156 端点全量轮转，理论额外开销
   约 1.5ms/轮（纯函数，无 I/O）。
2. **缓存身份**构造 p50 ≈ 5.7µs；命中/未命中路径都在亚微秒到微秒级，
   计时器分辨率导致的噪声已标记 `INCONCLUSIVE`。
3. **Scheduler** 一次 enqueue+claim+succeed（3 个事务、3 次 fsync）p50 ≈ 30ms，
   p99 235ms（SQLite 文件增长 / OS 调度），吞吐约 28 次完整周期/秒。
4. **Ledger register** p50 ≈ 9ms（每次 append + meta 更新），verify ≈ 0.2ms。
5. 所有 `INCONCLUSIVE` 都是计时噪声（cv > 0.5 或 p95/p50 > 3），**不是**性能问题结论。

## 4. 与 M6.7.5 的关系

M6.7.5 为 `BASELINE_UNAVAILABLE`，没有可比的旧数字。
本轮**不声明**“提升/下降 x%”；本基线用于后续同等环境下的回归比较。

## 5. 已知限制

- 单机、单 worker、warm 状态；未测 cold start、并发、跨进程；
- 未测真实研究库（避免写/锁风险）；
- 未测真实 HTTP 请求全链路（B12 用 synthetic harness）；
- 微基准受 Windows 计时器分辨率影响，亚微秒项只作数量级参考。
